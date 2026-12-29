"""Download the pinned CLI tools, refusing any archive whose SHA-256 is not the locked one.

    python scripts/tools.py install            # into .tools/ (ignored by git)
    python scripts/tools.py install --dir DIR  # anywhere else
    python scripts/tools.py install --lock media.lock.json   # the recording tools (CI only)

Versions, URLs and checksums live in ``tools.lock.json``. Nothing is installed system-wide:
the checks look for tools in ``TOOLS_DIR``, then ``.tools/``, then ``PATH``.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import platform
import shutil
import ssl
import sys
import tarfile
import urllib.request
import zipfile
from collections.abc import Callable
from pathlib import Path, PurePosixPath

REPO_ROOT = Path(__file__).resolve().parent.parent
LOCK_FILE = REPO_ROOT / "tools.lock.json"
# Only the CI job that records the demo needs these; the default lock stays minimal.
MEDIA_LOCK_FILE = REPO_ROOT / "media.lock.json"
DEFAULT_DIR = REPO_ROOT / ".tools"

_MACHINES = {"amd64": "amd64", "x86_64": "amd64", "arm64": "arm64", "aarch64": "arm64"}


class UnsupportedPlatform(RuntimeError):
    """The lock file has no asset for this operating system and CPU."""


class ChecksumMismatch(RuntimeError):
    """The downloaded bytes are not the ones that were locked."""


class ToolNotFound(RuntimeError):
    """The tool is not installed, or its archive does not contain it."""


def load_lock(path: Path = LOCK_FILE) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def platform_key(system: str | None = None, machine: str | None = None) -> str:
    system = (system or platform.system()).lower()
    machine = (machine or platform.machine()).lower()
    return f"{system}-{_MACHINES.get(machine, machine)}"


def asset_for(lock: dict, tool: str, key: str) -> dict:
    assets = lock[tool]["assets"]
    if key not in assets:
        supported = ", ".join(sorted(assets))
        raise UnsupportedPlatform(f"{tool}: no pinned asset for {key} (supported: {supported})")
    return assets[key]


def ssl_context() -> ssl.SSLContext:
    """A verifying TLS context, backed by the operating system's trust store when possible.

    Python's bundled OpenSSL and the OS store can disagree (seen on Windows: a host the OS
    accepts is rejected as "certificate has expired"). ``truststore`` delegates verification
    to the OS; without it the standard verifying context is used. Verification is never off.
    """
    try:
        import truststore
    except ImportError:
        return ssl.create_default_context()
    return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)


def _download(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=120, context=ssl_context()) as response:
        return response.read()


def _binary_name(binary: str, key: str) -> str:
    return f"{binary}.exe" if key.startswith("windows") else binary


def _read_member(archive: bytes, url: str, wanted: str) -> bytes | None:
    """Return the bytes of the archive member whose file name is ``wanted``.

    An asset that is neither a zip nor a tarball is the binary itself.
    """
    if not url.endswith((".zip", ".tar.gz", ".tgz")):
        return archive
    if url.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
            for name in bundle.namelist():
                if PurePosixPath(name).name == wanted:
                    return bundle.read(name)
        return None
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as bundle:
        for member in bundle.getmembers():
            if member.isfile() and PurePosixPath(member.name).name == wanted:
                return bundle.extractfile(member).read()
    return None


def install(
    tool: str,
    lock: dict,
    dest: Path,
    key: str | None = None,
    fetch: Callable[[str], bytes] = _download,
) -> Path:
    """Download, verify, then write only the tool's binary into ``dest``."""
    key = key or platform_key()
    asset = asset_for(lock, tool, key)
    archive = fetch(asset["url"])

    actual = hashlib.sha256(archive).hexdigest()
    if actual != asset["sha256"]:
        raise ChecksumMismatch(
            f"{tool}: SHA-256 of {asset['url']} is {actual}, the lock says {asset['sha256']}"
        )

    wanted = _binary_name(lock[tool]["binary"], key)
    data = _read_member(archive, asset["url"], wanted)
    if data is None:
        raise ToolNotFound(f"{tool}: {wanted} is not inside {asset['url']}")

    # Only the file name is used, so a member path can never leave ``dest``.
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / wanted
    target.write_bytes(data)
    target.chmod(0o755)
    return target


def find_tool(name: str, tools_dir: Path | None = None) -> str:
    """Path of an installed tool: explicit folder, ``TOOLS_DIR``, ``.tools/``, then ``PATH``."""
    file_name = _binary_name(name, platform_key())
    folders = [tools_dir, os.environ.get("TOOLS_DIR"), DEFAULT_DIR]
    for folder in filter(None, folders):
        candidate = Path(folder) / file_name
        if candidate.is_file():
            return str(candidate)
    found = shutil.which(name)
    if found:
        return found
    raise ToolNotFound(f"{name} not found; run: python scripts/tools.py install")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    install_cmd = commands.add_parser("install", help="download and verify the pinned tools")
    install_cmd.add_argument("--dir", type=Path, default=DEFAULT_DIR, help="target folder")
    install_cmd.add_argument("--lock", type=Path, default=LOCK_FILE, help="lock file to read")
    install_cmd.add_argument("tools", nargs="*", help="subset to install (default: all)")
    args = parser.parse_args(argv)

    lock = load_lock(args.lock)
    for tool in args.tools or sorted(lock):
        path = install(tool, lock, args.dir)
        print(f"{tool} {lock[tool]['version']} sha256 ok -> {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
