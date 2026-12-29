"""The tool installer: pinned versions, and nothing runs unless its SHA-256 matches."""

import hashlib
import io
import re
import ssl
import tarfile
import zipfile

import pytest
import truststore

import tools


def _zip(members: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def _tar_gz(members: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def _lock_for(archive: bytes, url: str, key: str) -> dict:
    digest = hashlib.sha256(archive).hexdigest()
    return {
        "demo": {
            "version": "v1.0.0",
            "binary": "demo",
            "assets": {key: {"url": url, "sha256": digest}},
        }
    }


# --- the committed lock file ---------------------------------------------------------------


def test_every_locked_asset_is_https_versioned_and_has_a_sha256():
    lock = tools.load_lock()

    assert set(lock) == {"helm", "kubeconform", "actionlint"}
    for name, tool in lock.items():
        assert re.fullmatch(r"v\d+\.\d+\.\d+", tool["version"]), name
        for key, asset in tool["assets"].items():
            assert asset["url"].startswith("https://"), (name, key)
            assert tool["version"].lstrip("v") in asset["url"], (name, key)
            assert re.fullmatch(r"[0-9a-f]{64}", asset["sha256"]), (name, key)


def test_every_tool_supports_the_same_platforms():
    lock = tools.load_lock()

    platforms = {name: set(tool["assets"]) for name, tool in lock.items()}

    assert platforms["helm"] == platforms["kubeconform"] == platforms["actionlint"]
    assert {"windows-amd64", "linux-amd64"} <= platforms["helm"]


# --- platform selection --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("system", "machine", "expected"),
    [
        ("Windows", "AMD64", "windows-amd64"),
        ("Linux", "x86_64", "linux-amd64"),
        ("Darwin", "arm64", "darwin-arm64"),
        ("Linux", "aarch64", "linux-arm64"),
    ],
)
def test_platform_key_normalises_system_and_machine(system, machine, expected):
    assert tools.platform_key(system, machine) == expected


def test_an_unsupported_platform_is_named_with_the_supported_ones():
    lock = _lock_for(b"x", "https://example.invalid/demo.zip", "linux-amd64")

    with pytest.raises(tools.UnsupportedPlatform) as error:
        tools.asset_for(lock, "demo", "plan9-mips")

    assert "plan9-mips" in str(error.value)
    assert "linux-amd64" in str(error.value)


# --- install: verify first, extract second -------------------------------------------------


def test_a_tampered_download_is_refused_and_nothing_is_written(tmp_path):
    good = _zip({"demo.exe": b"real"})
    lock = _lock_for(good, "https://example.invalid/demo.zip", "windows-amd64")
    tampered = _zip({"demo.exe": b"evil"})

    with pytest.raises(tools.ChecksumMismatch) as error:
        tools.install("demo", lock, tmp_path, "windows-amd64", fetch=lambda url: tampered)

    assert "demo" in str(error.value)
    assert list(tmp_path.iterdir()) == []


def test_the_binary_is_extracted_from_a_zip_even_when_nested(tmp_path):
    archive = _zip({"windows-amd64/demo.exe": b"binary", "windows-amd64/LICENSE": b"text"})
    lock = _lock_for(archive, "https://example.invalid/demo.zip", "windows-amd64")

    installed = tools.install("demo", lock, tmp_path, "windows-amd64", fetch=lambda url: archive)

    assert installed == tmp_path / "demo.exe"
    assert installed.read_bytes() == b"binary"
    assert [path.name for path in tmp_path.iterdir()] == ["demo.exe"]


def test_the_binary_is_extracted_from_a_tar_gz(tmp_path):
    archive = _tar_gz({"linux-amd64/demo": b"binary", "linux-amd64/README.md": b"text"})
    lock = _lock_for(archive, "https://example.invalid/demo.tar.gz", "linux-amd64")

    installed = tools.install("demo", lock, tmp_path, "linux-amd64", fetch=lambda url: archive)

    assert installed == tmp_path / "demo"
    assert installed.read_bytes() == b"binary"


def test_a_member_with_a_path_escape_never_leaves_the_target_folder(tmp_path):
    target = tmp_path / "bin"
    archive = _zip({"../../demo.exe": b"binary"})
    lock = _lock_for(archive, "https://example.invalid/demo.zip", "windows-amd64")

    installed = tools.install("demo", lock, target, "windows-amd64", fetch=lambda url: archive)

    assert installed == target / "demo.exe"
    assert [path.name for path in tmp_path.iterdir()] == ["bin"]


def test_an_archive_without_the_binary_is_an_error(tmp_path):
    archive = _zip({"README.md": b"text"})
    lock = _lock_for(archive, "https://example.invalid/demo.zip", "windows-amd64")

    with pytest.raises(tools.ToolNotFound):
        tools.install("demo", lock, tmp_path, "windows-amd64", fetch=lambda url: archive)


# --- finding an installed tool -------------------------------------------------------------


def test_find_tool_prefers_the_given_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "")
    name = "demo.exe" if tools.platform_key().startswith("windows") else "demo"
    (tmp_path / name).write_bytes(b"binary")

    assert tools.find_tool("demo", tmp_path) == str(tmp_path / name)


def test_find_tool_says_how_to_install_when_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "")
    monkeypatch.delenv("TOOLS_DIR", raising=False)

    with pytest.raises(tools.ToolNotFound) as error:
        tools.find_tool("demo", tmp_path)

    assert "scripts/tools.py install" in str(error.value)


# --- downloads always verify certificates --------------------------------------------------


def test_downloads_verify_the_server_certificate_and_host_name():
    context = tools.ssl_context()

    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname is True


def test_downloads_use_the_operating_system_trust_store_when_truststore_is_installed():
    assert isinstance(tools.ssl_context(), truststore.SSLContext)


# --- raw binaries and the media lock -------------------------------------------------------


def test_a_raw_binary_asset_is_verified_and_written_under_the_locked_name(tmp_path):
    binary = b"\x7fELF-not-an-archive"
    lock = _lock_for(binary, "https://example.invalid/demo-x86_64-unknown-linux-gnu", "linux-amd64")

    installed = tools.install("demo", lock, tmp_path, "linux-amd64", fetch=lambda url: binary)

    assert installed == tmp_path / "demo"
    assert installed.read_bytes() == binary


def test_a_tampered_raw_binary_is_refused_and_nothing_is_written(tmp_path):
    lock = _lock_for(b"real", "https://example.invalid/demo-linux", "linux-amd64")

    with pytest.raises(tools.ChecksumMismatch):
        tools.install("demo", lock, tmp_path, "linux-amd64", fetch=lambda url: b"evil")

    assert list(tmp_path.iterdir()) == []


def test_the_media_tools_are_locked_with_the_same_guarantees_as_the_others():
    lock = tools.load_lock(tools.MEDIA_LOCK_FILE)

    assert set(lock) == {"asciinema", "agg"}
    for name, tool in lock.items():
        assert re.fullmatch(r"v\d+\.\d+\.\d+", tool["version"]), name
        assert "linux-amd64" in tool["assets"], name
        for key, asset in tool["assets"].items():
            assert asset["url"].startswith("https://"), (name, key)
            assert tool["version"] in asset["url"], (name, key)
            assert re.fullmatch(r"[0-9a-f]{64}", asset["sha256"]), (name, key)


def test_the_default_lock_does_not_pull_in_the_media_tools():
    assert "agg" not in tools.load_lock()
