"""A tiny local HTTP server that imitates the GIF website.

Used by the tests (no network access needed) and handy for trying the app by hand::

    python -m tests.fake_gif_server --port 8000
    CHECK_GIF_URL=http://127.0.0.1:8000/gif_decisions.html python script.py

Every page from tests/fixtures is served with ``{{TODAY}}`` / ``{{YESTERDAY}}``
replaced by real dates (YYYY-MM-DD). Extra endpoints simulate failures:

* ``/status/<code>`` - responds with the given HTTP status,
* ``/slow`` - waits ``SLOW_SECONDS`` before answering (timeout tests).
"""

from __future__ import annotations

import argparse
import contextlib
import threading
import time
from datetime import date, timedelta
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

FIXTURES = Path(__file__).resolve().parent / "fixtures"
SLOW_SECONDS = 2.0


def render(template: str, today: date) -> str:
    return template.replace("{{TODAY}}", today.isoformat()).replace(
        "{{YESTERDAY}}", (today - timedelta(days=1)).isoformat()
    )


class FakeGifServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port: int = 0, today: date | None = None) -> None:
        super().__init__(("127.0.0.1", port), _Handler)
        self.today = today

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
        path = self.path.split("?", 1)[0].lstrip("/") or "gif_decisions.html"
        if path.startswith("status/"):
            self._send(int(path.removeprefix("status/")), f"<html><body>{path}</body></html>")
        elif path == "slow":
            time.sleep(SLOW_SECONDS)
            self._send(HTTPStatus.OK, "<html><body>slow</body></html>")
        else:
            file = (FIXTURES / path).resolve()
            if file.parent != FIXTURES or not file.is_file():
                self._send(HTTPStatus.NOT_FOUND, "<html><body>Not found</body></html>")
                return
            today = self.server.today or date.today()
            self._send(HTTPStatus.OK, render(file.read_text(encoding="utf-8"), today))

    def _send(self, status: int, body: str) -> None:
        payload = body.encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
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
        print(f"Serving fake GIF page at {server.url('gif_decisions.html')} (Ctrl+C to stop)")
        with contextlib.suppress(KeyboardInterrupt):
            server.serve_forever()


if __name__ == "__main__":
    main()
