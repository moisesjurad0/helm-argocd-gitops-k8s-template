"""A throwaway, read-only Git server over smart HTTP, for the end-to-end story.

    python scripts/git_http_server.py ROOT --port 8099

Serves every bare repository under ROOT (``ROOT/gitops.git`` at ``/gitops.git``) by handing
each request to ``git http-backend``, so a commit pushed to the bare repository on disk is
served at once. Nothing is written through it and there is no authentication: it exists so
Argo CD, inside a kind cluster, can follow a repository that the story can commit to.

A plain file server is not enough: Argo CD lists refs with a client that only speaks the smart
protocol ("failed to list refs: unexpected EOF" otherwise).
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def _read_body(handler: BaseHTTPRequestHandler) -> bytes:
    if handler.headers.get("Transfer-Encoding", "").lower() == "chunked":
        body = b""
        while True:
            size = int(handler.rfile.readline().split(b";")[0].strip() or b"0", 16)
            if size == 0:
                handler.rfile.readline()
                return body
            body += handler.rfile.read(size)
            handler.rfile.readline()
    return handler.rfile.read(int(handler.headers.get("Content-Length") or 0))


def make_handler(root: Path) -> type[BaseHTTPRequestHandler]:
    class GitHandler(BaseHTTPRequestHandler):
        def _serve(self) -> None:
            path, _, query = self.path.partition("?")
            body = _read_body(self)
            environment = {
                "PATH": os.environ.get("PATH", ""),
                "GIT_PROJECT_ROOT": str(root),
                "GIT_HTTP_EXPORT_ALL": "1",
                "REQUEST_METHOD": self.command,
                "PATH_INFO": path,
                "QUERY_STRING": query,
                "CONTENT_TYPE": self.headers.get("Content-Type", ""),
                "CONTENT_LENGTH": str(len(body)),
                "REMOTE_ADDR": self.client_address[0],
            }
            if "Content-Encoding" in self.headers:
                environment["HTTP_CONTENT_ENCODING"] = self.headers["Content-Encoding"]
            if "Git-Protocol" in self.headers:
                environment["GIT_PROTOCOL"] = self.headers["Git-Protocol"]
            for key in ("SYSTEMROOT", "HOME", "USERPROFILE"):
                if key in os.environ:
                    environment[key] = os.environ[key]

            result = subprocess.run(
                ["git", "http-backend"], input=body, env=environment, capture_output=True
            )
            head, separator, payload = result.stdout.partition(b"\r\n\r\n")
            if not separator:
                self.send_error(500, "git http-backend produced no response")
                return
            status, headers = 200, []
            for line in head.decode("latin-1").split("\r\n"):
                name, _, value = line.partition(":")
                if name.lower() == "status":
                    status = int(value.split()[0])
                elif name:
                    headers.append((name, value.strip()))
            self.send_response(status)
            for name, value in headers:
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        do_GET = do_POST = _serve  # noqa: N815

        def log_message(self, format: str, *args) -> None:  # noqa: A002
            """Quiet: the story's terminal is the recording."""

    return GitHandler


def make_server(root: Path, host: str, port: int) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), make_handler(root))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("root", type=Path, help="folder holding the bare repositories")
    parser.add_argument("--host", default="0.0.0.0")  # noqa: S104 - reachable from kind on purpose
    parser.add_argument("--port", type=int, default=8099)
    args = parser.parse_args(argv)

    make_server(args.root.resolve(), args.host, args.port).serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
