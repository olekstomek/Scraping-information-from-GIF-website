from collections.abc import Iterator
from datetime import date

import pytest

from tests.fake_gif_server import FakeGifServer

TODAY = date(2026, 12, 10)


@pytest.fixture(scope="session")
def fake_gif() -> Iterator[FakeGifServer]:
    """Local imitation of the GIF website; 'today' is fixed so the tests are deterministic."""
    server = FakeGifServer(port=0, today=TODAY)
    server.start_in_background()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture(autouse=True)
def no_real_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail loudly if any test tries to reach a host other than the local fake server."""
    import socket

    real_connect = socket.socket.connect

    def guarded_connect(self: socket.socket, address: object) -> object:
        host = address[0] if isinstance(address, tuple) else address
        if host not in {"127.0.0.1", "localhost", "::1"}:
            raise RuntimeError(f"Network access to {host!r} is not allowed in tests")
        return real_connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
