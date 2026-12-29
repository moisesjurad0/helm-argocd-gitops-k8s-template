"""Turn the recording of the end-to-end run into a GIF and a video.

The CI job `e2e-kind` records two things while it deploys with Argo CD:

- ``e2e.cast``: the terminal session (asciinema), and
- ``ui/ui-<milliseconds>.png``: screenshots of the Argo CD web UI (scripts/ui_capture.py).

This script renders them, and refuses a GIF that is too small to read or too big for GitHub:

    python scripts/media.py render --cast e2e.cast --ui-frames ui/ --out docs/media

It needs ``agg`` (``python scripts/tools.py install --lock media.lock.json`` installs it) and
``ffmpeg`` (on the PATH, or from the pinned ``imageio-ffmpeg`` wheel in requirements-media.txt).
"""

from __future__ import annotations

import argparse
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

import tools

# The quality bar set by the repository owner: sharp, readable at 100 %, small enough for GitHub.
GIF_MIN_WIDTH = 1200
GIF_MAX_BYTES = 10 * 1000 * 1000
# One canvas for every segment of the video, so the pieces join without re-encoding.
CANVAS_WIDTH = 1920
CANVAS_HEIGHT = 1080
VIDEO_FPS = 10

GIF_NAME = "gitops-e2e.gif"
VIDEO_NAME = "gitops-e2e.mp4"


class BadMedia(RuntimeError):
    """The input is unusable or the output misses the quality bar."""


def gif_size(data: bytes) -> tuple[int, int]:
    """Width and height from the GIF header (the logical screen descriptor)."""
    if data[:6] not in (b"GIF87a", b"GIF89a"):
        raise BadMedia("not a GIF")
    width, height = struct.unpack("<HH", data[6:10])
    return width, height


def check_gif(path: Path) -> None:
    size = path.stat().st_size
    width, height = gif_size(path.read_bytes()[:10])
    if width < GIF_MIN_WIDTH:
        raise BadMedia(f"{path.name} is {width}x{height}: narrower than {GIF_MIN_WIDTH} px")
    if size >= GIF_MAX_BYTES:
        raise BadMedia(f"{path.name} is {size / 1e6:.1f} MB: GitHub wants under 10 MB")


def agg_command(agg: str, cast: str, gif: str) -> list[str]:
    """Big monospace text and a capped frame rate: idle time and fps go before resolution."""
    options = {
        "--font-size": "20",
        "--line-height": "1.35",
        "--theme": "github-dark",
        "--idle-time-limit": "3",
        "--fps-cap": "10",
        "--last-frame-duration": "5",
    }
    return [agg, *(part for pair in options.items() for part in pair), cast, gif]


def ui_frames(directory: Path, last_frame_seconds: float) -> list[tuple[str, float]]:
    """Each screenshot stays on screen until the next one was taken."""
    names = sorted(path.name for path in directory.glob("ui-*.png"))
    if not names:
        raise BadMedia(f"no frames (ui-*.png) in {directory}")
    millis = [int(name.removeprefix("ui-").removesuffix(".png")) for name in names]
    seconds = [(after - before) / 1000 for before, after in zip(millis, millis[1:], strict=False)]
    return list(zip(names, [*seconds, last_frame_seconds], strict=True))


def stills(ui_dir: Path, last_frame: str) -> dict[str, Path]:
    """Full-size stills for the README: the healthy list (if the run got there) and the end."""
    kept = {}
    if (ui_dir / "apps-healthy.png").exists():
        kept["argocd-apps.png"] = ui_dir / "apps-healthy.png"
    kept["argocd-prod-tree.png"] = ui_dir / last_frame
    return kept


def ffconcat(frames: list[tuple[str, float]]) -> str:
    """An ffmpeg concat list; the last file is repeated because its duration is otherwise lost."""
    lines = ["ffconcat version 1.0"]
    for name, seconds in frames:
        lines += [f"file '{name}'", f"duration {seconds:.3f}"]
    lines.append(f"file '{frames[-1][0]}'")
    return "\n".join(lines)


def segment_command(ffmpeg: str, source: list[str], output: str) -> list[str]:
    """Scale to fit, centre on the shared canvas, encode with the settings every segment shares."""
    fit = (
        f"fps={VIDEO_FPS},"
        f"scale={CANVAS_WIDTH}:{CANVAS_HEIGHT}:force_original_aspect_ratio=decrease:flags=lanczos,"
        f"pad={CANVAS_WIDTH}:{CANVAS_HEIGHT}:(ow-iw)/2:(oh-ih)/2:color=black,"
        "format=yuv420p"
    )
    return [
        ffmpeg,
        "-y",
        "-loglevel",
        "error",
        *source,
        "-vf",
        fit,
        "-c:v",
        "libx264",
        "-preset",
        "slow",
        "-crf",
        "18",
        "-movflags",
        "+faststart",
        output,
    ]


def _wheel_ffmpeg() -> str | None:
    """The static ffmpeg inside the pinned ``imageio-ffmpeg`` wheel, if it is installed."""
    try:
        import imageio_ffmpeg
    except ImportError:
        return None
    return imageio_ffmpeg.get_ffmpeg_exe()


def find_ffmpeg() -> str:
    found = shutil.which("ffmpeg") or _wheel_ffmpeg()
    if found is None:
        raise BadMedia("ffmpeg not found: put it on the PATH, or pip install imageio-ffmpeg")
    return found


def run(command: list[str]) -> None:
    print("+", " ".join(command), flush=True)
    subprocess.run(command, check=True)


def render(cast: Path, ui_dir: Path, out: Path) -> None:
    agg = tools.find_tool("agg")
    ffmpeg = find_ffmpeg()
    frames = ui_frames(ui_dir, last_frame_seconds=4.0)

    out.mkdir(parents=True, exist_ok=True)
    gif = out / GIF_NAME
    run(agg_command(agg, str(cast), str(gif)))
    check_gif(gif)

    with tempfile.TemporaryDirectory() as scratch:
        work = Path(scratch)
        for name, source in stills(ui_dir, frames[-1][0]).items():
            shutil.copy(source, out / name)
        listing = work / "ui.txt"
        # The list names frames relative to itself, so they are copied next to it.
        listing.write_text(ffconcat(frames), encoding="utf-8")
        for name, _ in frames:
            shutil.copy(ui_dir / name, work / name)
        run(segment_command(ffmpeg, ["-i", str(gif)], str(work / "terminal.mp4")))
        run(
            segment_command(
                ffmpeg, ["-f", "concat", "-safe", "0", "-i", str(listing)], str(work / "ui.mp4")
            )
        )
        joined = work / "list.txt"
        joined.write_text("file 'terminal.mp4'\nfile 'ui.mp4'\n", encoding="utf-8")
        run(
            [ffmpeg, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(joined)]
            + ["-c", "copy", "-movflags", "+faststart", str(out / VIDEO_NAME)]
        )

    width, height = gif_size((out / GIF_NAME).read_bytes()[:10])
    print(f"{GIF_NAME}: {width}x{height}, {(out / GIF_NAME).stat().st_size / 1e6:.2f} MB")
    print(f"{VIDEO_NAME}: {(out / VIDEO_NAME).stat().st_size / 1e6:.2f} MB")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    render_cmd = commands.add_parser("render", help="render the GIF and the video")
    render_cmd.add_argument("--cast", type=Path, required=True, help="asciinema recording")
    render_cmd.add_argument("--ui-frames", type=Path, required=True, help="folder of ui-*.png")
    render_cmd.add_argument("--out", type=Path, required=True, help="where the media goes")
    args = parser.parse_args(argv)

    try:
        render(args.cast, args.ui_frames, args.out)
    except (BadMedia, subprocess.CalledProcessError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
