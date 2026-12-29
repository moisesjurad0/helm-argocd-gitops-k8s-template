"""The throwaway Git server of the end-to-end story: smart HTTP, because Argo CD needs it.

Argo CD lists refs with a client that only speaks the smart protocol; a plain file server
("dumb" HTTP) fails with "failed to list refs: unexpected EOF". This is the first thing found
by running the story on a real cluster, so it is pinned here.
"""

import shutil
import subprocess
import threading
from pathlib import Path

import pytest

import git_http_server

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")


def git(*args: str, cwd: Path | None = None) -> str:
    result = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


@pytest.fixture
def served(tmp_path):
    """A bare repository with one commit on main, served on a free local port."""
    server_root = tmp_path / "server"
    bare = server_root / "gitops.git"
    bare.parent.mkdir()
    git("init", "--quiet", "--bare", "--initial-branch=main", str(bare))
    work = tmp_path / "work"
    git("init", "--quiet", "--initial-branch=main", str(work))
    (work / "values.yaml").write_text("replicaCount: 2\n", encoding="utf-8")
    git("add", "--all", cwd=work)
    git("commit", "--quiet", "--message", "first", cwd=work)
    git("push", "--quiet", str(bare), "main", cwd=work)

    server = git_http_server.make_server(server_root, host="127.0.0.1", port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_address[1]}/gitops.git"
    yield url, bare, work
    server.shutdown()
    server.server_close()


def test_the_branch_is_listed_with_the_smart_protocol(served):
    url, _bare, work = served

    listing = git("ls-remote", url)

    assert f"{git('rev-parse', 'HEAD', cwd=work)}\trefs/heads/main" in listing


def test_a_commit_pushed_behind_the_servers_back_is_visible_at_once(served):
    url, bare, work = served
    (work / "values.yaml").write_text("replicaCount: 3\n", encoding="utf-8")
    git("commit", "--quiet", "--all", "--message", "scale", cwd=work)
    git("push", "--quiet", str(bare), "main", cwd=work)

    listing = git("ls-remote", url)

    assert f"{git('rev-parse', 'HEAD', cwd=work)}\trefs/heads/main" in listing


def test_the_repository_can_be_cloned_over_http(served, tmp_path):
    url, _bare, _work = served

    git("clone", "--quiet", url, str(tmp_path / "clone"))

    assert (tmp_path / "clone" / "values.yaml").read_text(encoding="utf-8") == "replicaCount: 2\n"


def test_a_repository_that_does_not_exist_is_an_error_not_a_hang(served):
    url, _bare, _work = served

    result = subprocess.run(
        ["git", "ls-remote", url.replace("gitops.git", "missing.git")],
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert result.returncode != 0
