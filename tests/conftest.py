from collections.abc import Iterator
from datetime import date

import pytest

from tests.fake_gif_server import FakeGifServer
from tests.fake_github_server import FakeGitHubServer

TODAY = date(2026, 12, 10)


@pytest.fixture(scope="session")
def fake_gif() -> Iterator[FakeGifServer]:
    """Local imitation of the GIF website; 'today' is fixed so the tests are deterministic."""
    server = FakeGifServer(port=0, today=TODAY)
    server.start_in_background()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture(scope="session")
def fake_github_server() -> Iterator[FakeGitHubServer]:
    server = FakeGitHubServer(port=0)
    server.start_in_background()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def fake_github(fake_github_server: FakeGitHubServer) -> FakeGitHubServer:
    """Local imitation of GitHub's latest-release API; starts as a repository without releases."""
    fake_github_server.reset()
    return fake_github_server


LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


@pytest.fixture(autouse=True)
def no_real_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail loudly if any test tries to reach a host other than the local fake server.

    Both the DNS lookup and the connection are blocked: guarding ``connect`` alone
    would still let a test send a DNS query for e.g. rdg.ezdrowie.gov.pl.
    Proxy variables are removed too: with HTTPS_PROXY set, requests connects to the
    proxy (which may be on localhost) and the proxy would reach the real site.
    """
    import socket

    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        monkeypatch.delenv(name, raising=False)

    real_connect = socket.socket.connect
    real_getaddrinfo = socket.getaddrinfo

    def guarded_connect(self: socket.socket, address: object) -> object:
        host = address[0] if isinstance(address, tuple) else address
        if host not in LOCAL_HOSTS:
            raise RuntimeError(f"Network access to {host!r} is not allowed in tests")
        return real_connect(self, address)

    def guarded_getaddrinfo(host: object, *args: object, **kwargs: object) -> object:
        name = host.decode() if isinstance(host, bytes) else host
        if name not in LOCAL_HOSTS:
            raise RuntimeError(f"DNS lookup of {name!r} is not allowed in tests")
        return real_getaddrinfo(host, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket, "getaddrinfo", guarded_getaddrinfo)


@pytest.fixture(autouse=True)
def isolated_config_dir(monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory) -> None:
    """No test may read or write the real user's settings."""
    monkeypatch.setenv("CHECK_GIF_CONFIG_DIR", str(tmp_path_factory.mktemp("config")))


@pytest.fixture(autouse=True)
def default_language() -> Iterator[None]:
    """Every test starts in the default language (Polish); the language is a global setting."""
    from check_gif import i18n

    i18n.set_language(i18n.DEFAULT_LANGUAGE)
    yield
    i18n.set_language(i18n.DEFAULT_LANGUAGE)


@pytest.fixture(scope="session")
def tk_interpreter() -> Iterator[object]:
    """One hidden Tk root (one Tcl interpreter) for the whole test session.

    Creating and destroying a Tk root for every test made Tk on Windows fail at random
    with an empty TclError while creating the button image of the *next* root. The real
    application has exactly one root for its whole life, so the tests now do the same.
    """
    tk = pytest.importorskip("tkinter")
    try:
        interpreter = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"no display available: {exc}")
    interpreter.withdraw()
    yield interpreter
    interpreter.destroy()
