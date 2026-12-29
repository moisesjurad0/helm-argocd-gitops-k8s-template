"""The recording pipeline: what it asks of agg and ffmpeg, and the quality gate on the GIF."""

import re
import struct
from pathlib import Path

import pytest

import media


def gif_bytes(width: int, height: int, size: int | None = None) -> bytes:
    header = b"GIF89a" + struct.pack("<HH", width, height) + b"\x00\x00\x00"
    return header.ljust(size or len(header), b"\x00")


# --- the quality gate ----------------------------------------------------------------------


def test_gif_size_reads_the_logical_screen_from_the_header():
    assert media.gif_size(gif_bytes(1272, 810)) == (1272, 810)


def test_gif_size_rejects_something_that_is_not_a_gif():
    with pytest.raises(media.BadMedia):
        media.gif_size(b"\x89PNG\r\n\x1a\n" + b"\x00" * 20)


def test_a_sharp_small_gif_passes_the_gate(tmp_path):
    gif = tmp_path / "demo.gif"
    gif.write_bytes(gif_bytes(1272, 810, size=3_000_000))

    media.check_gif(gif)


def test_a_gif_narrower_than_1200_px_is_refused(tmp_path):
    gif = tmp_path / "demo.gif"
    gif.write_bytes(gif_bytes(1199, 800))

    with pytest.raises(media.BadMedia, match="1200"):
        media.check_gif(gif)


def test_a_gif_of_ten_megabytes_or_more_is_refused(tmp_path):
    gif = tmp_path / "demo.gif"
    gif.write_bytes(gif_bytes(1272, 800, size=10 * 1000 * 1000))

    with pytest.raises(media.BadMedia, match="10 MB"):
        media.check_gif(gif)


# --- what agg is asked for -----------------------------------------------------------------


def test_agg_renders_big_readable_text_and_cuts_idle_time_before_resolution():
    command = media.agg_command("agg", "in.cast", "out.gif")

    assert command[0] == "agg"
    assert command[-2:] == ["in.cast", "out.gif"]
    options = dict(zip(command[1:-2:2], command[2:-2:2], strict=True))
    assert int(options["--font-size"]) >= 20
    assert int(options["--idle-time-limit"]) <= 3
    assert int(options["--fps-cap"]) <= 15
    assert options["--theme"]


# --- frames of the Argo CD UI --------------------------------------------------------------


def test_frame_durations_are_the_gaps_between_captures(tmp_path):
    for millis in (0, 400, 1500):
        (tmp_path / f"ui-{millis:08d}.png").write_bytes(b"png")

    frames = media.ui_frames(tmp_path, last_frame_seconds=3.0)

    assert [(name, round(seconds, 3)) for name, seconds in frames] == [
        ("ui-00000000.png", 0.4),
        ("ui-00000400.png", 1.1),
        ("ui-00001500.png", 3.0),
    ]


def test_the_concat_list_names_each_frame_with_its_duration_and_repeats_the_last():
    text = media.ffconcat([("a.png", 0.5), ("b.png", 2.0)])

    assert text.splitlines() == [
        "ffconcat version 1.0",
        "file 'a.png'",
        "duration 0.500",
        "file 'b.png'",
        "duration 2.000",
        "file 'b.png'",
    ]


def test_no_ui_frames_is_an_error_not_an_empty_video(tmp_path):
    with pytest.raises(media.BadMedia, match="no frames"):
        media.ui_frames(tmp_path, last_frame_seconds=3.0)


# --- ffmpeg --------------------------------------------------------------------------------


def test_every_video_segment_is_the_same_even_sized_h264_canvas():
    terminal = media.segment_command("ffmpeg", ["-i", "demo.gif"], "terminal.mp4")
    ui = media.segment_command("ffmpeg", ["-f", "concat", "-i", "ui.txt"], "ui.mp4")

    for command in (terminal, ui):
        joined = " ".join(command)
        assert "libx264" in joined
        assert "yuv420p" in joined
        assert f"pad={media.CANVAS_WIDTH}:{media.CANVAS_HEIGHT}" in joined
        assert "+faststart" in joined
    # Same encoder settings, so the segments can be joined without re-encoding.
    assert terminal[terminal.index("-c:v") : -1] == ui[ui.index("-c:v") : -1]
    assert media.CANVAS_WIDTH % 2 == 0 and media.CANVAS_HEIGHT % 2 == 0


# --- finding ffmpeg ------------------------------------------------------------------------


def test_an_ffmpeg_on_the_path_wins(monkeypatch):
    monkeypatch.setattr(media.shutil, "which", lambda name: "/usr/bin/ffmpeg")

    assert media.find_ffmpeg() == "/usr/bin/ffmpeg"


def test_without_one_on_the_path_the_pinned_wheel_provides_it(monkeypatch):
    monkeypatch.setattr(media.shutil, "which", lambda name: None)
    monkeypatch.setattr(media, "_wheel_ffmpeg", lambda: "/site-packages/ffmpeg-static")

    assert media.find_ffmpeg() == "/site-packages/ffmpeg-static"


def test_no_ffmpeg_anywhere_is_an_explained_error(monkeypatch):
    monkeypatch.setattr(media.shutil, "which", lambda name: None)
    monkeypatch.setattr(media, "_wheel_ffmpeg", lambda: None)

    with pytest.raises(media.BadMedia, match="imageio-ffmpeg"):
        media.find_ffmpeg()


# --- the stills kept next to the video -----------------------------------------------------


def test_stills_are_the_healthy_list_and_the_last_frame_of_the_resource_tree(tmp_path):
    for name in ("ui-00000000.png", "ui-00001000.png", "apps-healthy.png"):
        (tmp_path / name).write_bytes(b"png")

    stills = media.stills(tmp_path, last_frame="ui-00001000.png")

    assert stills == {
        "argocd-apps.png": tmp_path / "apps-healthy.png",
        "argocd-prod-tree.png": tmp_path / "ui-00001000.png",
    }


def test_the_list_still_is_optional_because_the_run_may_fail_before_it(tmp_path):
    (tmp_path / "ui-00000000.png").write_bytes(b"png")

    stills = media.stills(tmp_path, last_frame="ui-00000000.png")

    assert list(stills) == ["argocd-prod-tree.png"]


def test_the_ui_is_photographed_at_the_size_of_the_video_canvas_so_nothing_is_rescaled():
    source = (Path(__file__).resolve().parents[2] / "scripts" / "ui_capture.py").read_text(
        encoding="utf-8"
    )

    viewport = re.search(r'VIEWPORT = \{"width": (\d+), "height": (\d+)\}', source)
    assert viewport, "VIEWPORT not found in ui_capture.py"
    assert (int(viewport.group(1)), int(viewport.group(2))) == (
        media.CANVAS_WIDTH,
        media.CANVAS_HEIGHT,
    )
