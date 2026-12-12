"""A tiny local HTTP server that imitates GitHub's "latest release" API, for the update check.

The answer is set by the test::

    server.respond(200, {"tag_name": "v9.0.0", "html_url": "https://github.com/..."})
    server.respond(404, {"message": "Not Found"})
    server.respond(403, {"message": "API rate limit exceeded"}, {"X-RateLimit-Remaining": "0"})

``server.requests`` records the path and headers of every request. Handy by hand as well::

    python -m tests.fake_github_server --port 8001 --tag v9.0.0
    CHECK_GIF_UPDATES_URL=http://127.0.0.1:8001/releases/latest python script.py
"""

from __future__ import annotations

import argparse
import contextlib
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

RELEASE_PAGE = "https://github.com/olekstomek/Scraping-information-from-GIF-website/releases/tag/{tag}"


def release(tag: str, **extra: object) -> dict[str, object]:
    """The fields of a GitHub release the app reads (the real answer has many more)."""
    return {
        "tag_name": tag,
        "name": tag,
        "html_url": RELEASE_PAGE.format(tag=tag),
        "draft": False,
        "prerelease": False,
        "body": "Release notes",
        **extra,
    }


class FakeGitHubServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port: int = 0) -> None:
        super().__init__(("127.0.0.1", port), _Handler)
        self.requests: list[tuple[str, dict[str, str]]] = []
        self.delay = 0.0
        self.reset()

    def reset(self) -> None:
        # A repository without releases, until a test says otherwise.
        self.respond(404, {"message": "Not Found"})
        self.requests.clear()
        self.delay = 0.0

    def respond(self, status: int, body: object, headers: dict[str, str] | None = None) -> None:
        payload = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        self.response = (status, payload, headers or {})

    @property
    def url(self) -> str:
        host, port = self.server_address[:2]
        return f"http://{host}:{port}/repos/olekstomek/Scraping-information-from-GIF-website/releases/latest"

    def start_in_background(self) -> threading.Thread:
        thread = threading.Thread(target=self.serve_forever, daemon=True)
        thread.start()
        return thread


class _Handler(BaseHTTPRequestHandler):
    server: FakeGitHubServer

    def do_GET(self) -> None:
        self.server.requests.append((self.path, dict(self.headers.items())))
        if self.server.delay:
            time.sleep(self.server.delay)
        status, payload, headers = self.server.response
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            for name, value in headers.items():
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        except BrokenPipeError, ConnectionResetError:
            pass  # the client gave up (timeout test)

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002 - signature from stdlib
        pass


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=8001)
    parser.add_argument("--tag", default="v9.0.0", help="the tag of the newest release")
    args = parser.parse_args()
    with FakeGitHubServer(args.port) as server:
        server.respond(200, release(args.tag))
        print(f"Serving the fake latest release {args.tag} at {server.url} (Ctrl+C to stop)")
        with contextlib.suppress(KeyboardInterrupt):
            server.serve_forever()


if __name__ == "__main__":
    main()
