"""Desktop notifications: desktop-notifier runs in its own asyncio loop, callbacks come back to Tk."""

import sys
import time

import pytest

from check_gif import notify
from check_gif.notify import Toast, Toasts

tk = pytest.importorskip("tkinter")


class FakeNotifier:
    """Behaves like desktop-notifier's DesktopNotifier: a notification the system does not take
    raises nothing, it is only logged, and on_dispatched is not called (``shown=False``)."""

    def __init__(self, shown: bool = True, authorised: bool = True, fail: Exception | None = None) -> None:
        self.shown = shown
        self.authorised = authorised
        self.fail = fail
        self.sent: list[dict] = []

    async def has_authorisation(self) -> bool:
        return self.authorised

    async def send(self, **kwargs) -> str:
        if self.fail is not None:
            raise self.fail
        self.sent.append(kwargs)
        if self.shown:
            kwargs["on_dispatched"]()
        return "id"


def pump(root, condition, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "condition not met in time"
        root.update()
        time.sleep(0.01)


@pytest.fixture
def toasts(tk_interpreter):
    made: list[Toasts] = []

    def factory(notifier: FakeNotifier) -> Toasts:
        t = Toasts(tk_interpreter, notifier_factory=lambda: notifier)
        made.append(t)
        return t

    yield factory
    for t in made:
        t.close()


def test_toast_with_buttons_and_click(toasts, tk_interpreter) -> None:
    notifier = FakeNotifier()
    calls: list[str] = []
    sender = toasts(notifier)

    sender.send(
        Toast(
            "2 nowe decyzje GIF",
            "• A\n• B",
            [("Pokaż listę", lambda: calls.append("list"))],
            lambda: calls.append("click"),
        ),
        on_failed=lambda exc: calls.append(f"failed {exc}"),
    ).result(timeout=5)

    (sent,) = notifier.sent
    assert (sent["title"], sent["message"]) == ("2 nowe decyzje GIF", "• A\n• B")
    assert [b.title for b in sent["buttons"]] == ["Pokaż listę"]
    # desktop-notifier calls these in its own thread; they must run in Tk's thread.
    sent["buttons"][0].on_pressed()
    sent["on_clicked"]()
    assert calls == []
    pump(tk_interpreter, lambda: len(calls) == 2)
    assert calls == ["list", "click"]


def test_failure_is_reported_in_the_tk_thread(toasts, tk_interpreter) -> None:
    failures: list[Exception] = []
    sender = toasts(FakeNotifier(fail=RuntimeError("no notification service")))

    future = sender.send(Toast("t", "m"), on_failed=failures.append)

    with pytest.raises(RuntimeError):
        future.result(timeout=5)
    pump(tk_interpreter, lambda: failures)
    assert str(failures[0]) == "no notification service"


def test_notification_not_taken_by_the_system_counts_as_failed(toasts, tk_interpreter) -> None:
    # The real library only logs "Notification failed" (e.g. no notification service on D-Bus).
    failures: list[Exception] = []
    sender = toasts(FakeNotifier(shown=False))

    future = sender.send(Toast("t", "m"), on_failed=failures.append)

    with pytest.raises(notify.NotificationError):
        future.result(timeout=5)
    pump(tk_interpreter, lambda: failures)
    assert isinstance(failures[0], notify.NotificationError)


def test_notifications_switched_off_for_the_app_count_as_failed(toasts, tk_interpreter) -> None:
    failures: list[Exception] = []
    notifier = FakeNotifier(authorised=False)
    sender = toasts(notifier)

    sender.send(Toast("t", "m"), on_failed=failures.append)

    pump(tk_interpreter, lambda: failures)
    assert "switched off" in str(failures[0])
    assert notifier.sent == []


def test_real_desktop_notifier_without_a_notification_service_counts_as_failed(
    toasts, tk_interpreter, monkeypatch
) -> None:
    """The real library, with no D-Bus session to reach: it raises nothing, the toast must still fail."""
    if not sys.platform.startswith("linux"):
        pytest.skip("D-Bus backend only")
    monkeypatch.delenv("DBUS_SESSION_BUS_ADDRESS", raising=False)
    monkeypatch.setenv("DISPLAY", "")
    failures: list[Exception] = []
    sender = Toasts(tk_interpreter)
    try:
        sender.send(Toast("t", "m"), on_failed=failures.append)
        pump(tk_interpreter, lambda: failures, timeout=10)
    finally:
        sender.close()

    assert isinstance(failures[0], notify.NotificationError)


def test_not_offered_where_unsupported(tk_interpreter, monkeypatch) -> None:
    monkeypatch.setattr(notify.sys, "platform", "darwin")

    assert Toasts.create(tk_interpreter) is None


def test_real_desktop_notifier_object_is_built_with_the_app_name(tk_interpreter, tmp_path) -> None:
    icon = tmp_path / "icon.png"
    icon.write_bytes(b"")
    sender = Toasts(tk_interpreter, icon_file=icon)
    try:
        notifier = sender._desktop_notifier()
    except Exception as exc:  # e.g. no D-Bus session on a CI machine
        pytest.skip(f"desktop-notifier cannot start here: {exc}")
    finally:
        sender.close()

    assert notifier.app_name == "RDG Checker"
