"""A tiny local HTTP server that imitates the GIF register.

Used by the tests (no network access needed) and handy for trying the app by hand::

    python -m tests.fake_gif_server --port 8000
    CHECK_GIF_URL=http://127.0.0.1:8000/register.xml python script.py

Every file from tests/fixtures is served with ``{{TODAY}}`` / ``{{YESTERDAY}}``
replaced by real dates (YYYY-MM-DD). Like a real web server it sends an ``ETag``
and answers ``304 Not Modified`` when the client sends a matching ``If-None-Match``.
Extra endpoints simulate failures:

* ``/status/<code>`` - responds with the given HTTP status,
* ``/slow`` - waits ``SLOW_SECONDS`` before answering (timeout tests).

``server.requests`` records the path and headers of every request.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import threading
import time
from datetime import date, timedelta
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

FIXTURES = Path(__file__).resolve().parent / "fixtures"
SLOW_SECONDS = 2.0
CONTENT_TYPES = {".xml": "application/xml", ".html": "text/html; charset=utf-8"}


def render(template: str, today: date) -> str:
    return template.replace("{{TODAY}}", today.isoformat()).replace(
        "{{YESTERDAY}}", (today - timedelta(days=1)).isoformat()
    )


class FakeGifServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port: int = 0, today: date | None = None) -> None:
        super().__init__(("127.0.0.1", port), _Handler)
        self.today = today
        self.requests: list[tuple[str, dict[str, str]]] = []

    @property
    def base_url(self) -> str:
        host, port = self.server_address[:2]
        return f"http://{host}:{port}"

    def url(self, path: str) -> str:
        return f"{self.base_url}/{path.lstrip('/')}"

    def start_in_background(self) -> threading.Thread:
        thread = threading.Thread(target=self.serve_forever, daemon=True)
        thread.start()
        return thread


class _Handler(BaseHTTPRequestHandler):
    server: FakeGifServer

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0].lstrip("/") or "register.xml"
        self.server.requests.append((path, dict(self.headers.items())))
        if path.startswith("status/"):
            self._send(int(path.removeprefix("status/")), "<html><body>error</body></html>", ".html")
        elif path == "slow":
            time.sleep(SLOW_SECONDS)
            self._send(HTTPStatus.OK, "<Decyzje/>", ".xml")
        else:
            file = (FIXTURES / path).resolve()
            if file.parent != FIXTURES or not file.is_file():
                self._send(HTTPStatus.NOT_FOUND, "<html><body>Not found</body></html>", ".html")
                return
            today = self.server.today or date.today()
            body = render(file.read_text(encoding="utf-8"), today)
            etag = '"' + hashlib.sha256(body.encode("utf-8")).hexdigest()[:16] + '"'
            if self.headers.get("If-None-Match") == etag:
                self._send(HTTPStatus.NOT_MODIFIED, "", file.suffix, etag)
            else:
                self._send(HTTPStatus.OK, body, file.suffix, etag)

    def _send(self, status: int, body: str, suffix: str, etag: str | None = None) -> None:
        payload = body.encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", CONTENT_TYPES.get(suffix, "application/octet-stream"))
            if etag:
                self.send_header("ETag", etag)
            if status != HTTPStatus.NOT_MODIFIED:
                self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            if status != HTTPStatus.NOT_MODIFIED:
                self.wfile.write(payload)
        except BrokenPipeError, ConnectionResetError:
            pass  # the client gave up (e.g. timeout test)

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002 - signature from stdlib
        pass


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    with FakeGifServer(args.port) as server:
        print(f"Serving the fake GIF register at {server.url('register.xml')} (Ctrl+C to stop)")
        with contextlib.suppress(KeyboardInterrupt):
            server.serve_forever()


if __name__ == "__main__":
    main()
