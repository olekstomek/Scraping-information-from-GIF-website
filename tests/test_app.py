"""GUI tests: run the real Tk window against the local fake GIF server.

They need a display; on a headless machine run them with ``xvfb-run pytest``.
Without a display they are skipped.
"""

import contextlib
import gc
import re
import time
from collections.abc import Callable, Iterator
from datetime import date
from pathlib import Path

import pytest

from tests.conftest import TODAY

tk = pytest.importorskip("tkinter")

from check_gif import app as app_module  # noqa: E402
from check_gif.app import CheckGifApp  # noqa: E402
from check_gif.scraper import LastSeen  # noqa: E402
from check_gif.settings import Settings, load_settings, save_settings  # noqa: E402
from check_gif.state import load_last_seen, save_last_seen  # noqa: E402


class Dialogs:
    """Records message boxes instead of showing them (they would block the test)."""

    def __init__(self, answer_yes: bool = True) -> None:
        self.answer_yes = answer_yes
        self.calls: list[tuple[str, str]] = []
        self.messages: list[str] = []

    def factory(self, kind: str, answer: object = None) -> Callable[..., object]:
        def dialog(title: str, message: str, **_: object) -> object:
            self.calls.append((kind, title))
            self.messages.append(message)
            return self.answer_yes if answer is None else answer

        return dialog

    def kinds(self) -> list[str]:
        return [kind for kind, _ in self.calls]


@pytest.fixture
def dialogs(monkeypatch: pytest.MonkeyPatch) -> Dialogs:
    recorder = Dialogs()
    for kind in ("askyesno", "askokcancel"):
        monkeypatch.setattr(app_module.messagebox, kind, recorder.factory(kind))
    for kind in ("showinfo", "showerror", "showwarning"):
        monkeypatch.setattr(app_module.messagebox, kind, recorder.factory(kind, "ok"))
    return recorder


@pytest.fixture
def opened_urls(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    urls: list[str] = []
    monkeypatch.setattr(app_module.webbrowser, "open", urls.append)
    return urls


@pytest.fixture(scope="session")
def tk_interpreter() -> Iterator[tk.Tk]:
    """One hidden Tk root (one Tcl interpreter) for the whole test session.

    Creating and destroying a Tk root for every test made Tk on Windows fail at random
    with an empty TclError while creating the button image of the *next* root. The real
    application has exactly one root for its whole life, so the tests now do the same.
    """
    try:
        interpreter = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"no display available: {exc}")
    interpreter.withdraw()
    yield interpreter
    interpreter.destroy()


@pytest.fixture
def root(tk_interpreter: tk.Tk) -> Iterator[tk.Toplevel]:
    """A fresh main window for each test: it has everything CheckGifApp uses from tk.Tk."""
    window = tk.Toplevel(tk_interpreter)
    yield window
    # The interpreter outlives the window: cancel the app's timers (countdown, polling), otherwise
    # they would fire during the next test and call commands of this destroyed window.
    for after_id in tk_interpreter.tk.splitlist(tk_interpreter.tk.call("after", "info")):
        tk_interpreter.after_cancel(after_id)
    with contextlib.suppress(tk.TclError):  # already closed by the test
        window.destroy()
    # Collect this window's Tk objects (e.g. PhotoImage) here, in the main thread, and not later
    # in a worker thread: "RuntimeError: main thread is not in main loop".
    gc.collect()


@pytest.fixture
def make_app(root, tmp_path: Path, fake_gif, monkeypatch, dialogs) -> Callable[..., CheckGifApp]:
    # The app asks for date.today(); pin it to the date used by the fake server.
    class FixedDate(app_module.date):
        @classmethod
        def today(cls):
            return TODAY

    monkeypatch.setattr(app_module, "date", FixedDate)

    def factory(
        page: str = "gif_decisions.html",
        settings: Settings | None = None,
        last_seen: LastSeen | None = None,
        system_autostart: object = None,
    ) -> CheckGifApp:
        settings_file = tmp_path / "settings.json"
        if settings is not None:
            save_settings(settings_file, settings)
        if last_seen is not None:
            save_last_seen(tmp_path / "last_seen.json", last_seen)
        return CheckGifApp(root, settings_file, url=fake_gif.url(page), system_autostart=system_autostart)

    return factory


def pump_until(root, condition: Callable[[], bool], timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError("condition not met in time")
        root.update()
        time.sleep(0.01)


def wait_for_check(app: CheckGifApp) -> None:
    """Wait for the check started when the window opened."""
    pump_until(app.root, lambda: app._pending is None and not app.last_check_label.cget("text").endswith(": -"))


def test_startup_check_finds_new_messages_and_opens_browser(make_app, dialogs, opened_urls) -> None:
    app = make_app()

    wait_for_check(app)

    assert app.status_label.cget("text") == "2 new messages on GIF website!"
    assert dialogs.kinds() == ["askyesno"]
    assert opened_urls == [app.url]
    message = dialogs.messages[0]
    assert re.search(r"• Paracetamolum Testowe 500 mg, tabletki\n   \(2/2 today, found at \d\d:\d\d\)", message)
    assert re.search(r"• Ibuprofenum Testowe 200 mg, kapsułki\n   \(1/2 today, found at \d\d:\d\d\)", message)
    assert message.index("Paracetamolum") < message.index("Ibuprofenum")


def test_the_same_messages_are_reported_only_once(make_app, dialogs, tmp_path) -> None:
    app = make_app()
    wait_for_check(app)
    assert load_last_seen(tmp_path / "last_seen.json") == LastSeen(TODAY, 2)

    app.start_check(manual=False)
    pump_until(app.root, lambda: app._pending is None)
    app.manual_check()
    pump_until(app.root, lambda: app._pending is None)

    assert dialogs.kinds() == ["askyesno"]
    assert app.status_label.cget("text") == "No new messages"


def test_seen_messages_are_remembered_after_restart(make_app, dialogs) -> None:
    # last_seen.json as left on disk by the previous run, which reported both of today's messages.
    app = make_app(last_seen=LastSeen(TODAY, 2))
    wait_for_check(app)

    assert dialogs.kinds() == []
    assert app.status_label.cget("text") == "No new messages"


def test_messages_published_since_last_seen_are_reported(make_app, dialogs) -> None:
    # The page has 2 from today and 1 from yesterday; the user last saw yesterday's one.
    app = make_app(last_seen=LastSeen(date(2026, 12, 9), 1))
    wait_for_check(app)

    assert app.status_label.cget("text") == "2 new messages on GIF website!"
    assert dialogs.kinds() == ["askyesno"]


def test_failed_automatic_check_shows_status_without_dialog(make_app, dialogs) -> None:
    app = make_app(page="status/500")

    wait_for_check(app)

    assert app.status_label.cget("text") == "Check failed"
    assert dialogs.kinds() == []


def test_failed_manual_check_shows_error_dialog(make_app, dialogs) -> None:
    app = make_app(page="no_table.html")
    wait_for_check(app)

    app.manual_check()
    pump_until(app.root, lambda: app._pending is None)

    assert dialogs.kinds() == ["showerror"]


def test_check_does_not_freeze_window(make_app) -> None:
    app = make_app(page="slow")

    # The request takes ~2 s, yet the event loop keeps running and the button is disabled meanwhile.
    started = time.monotonic()
    app.root.update()
    assert time.monotonic() - started < 0.5
    assert app.check_button.cget("state") == tk.DISABLED
    assert "Checking" in app.countdown_label.cget("text")


def test_disabled_automatic_checking_is_shown(make_app) -> None:
    app = make_app(settings=Settings(automatic_checking=False))
    wait_for_check(app)

    assert app.countdown_label.cget("text") == "Automatic checking disabled"


def test_manual_check_resets_countdown_when_configured(make_app) -> None:
    app = make_app(settings=Settings(interval_seconds=300, reset_timer_after_manual_check=True))
    wait_for_check(app)
    app.countdown.remaining = 42

    app.manual_check()

    assert app.countdown.remaining == 300


def test_manual_check_keeps_countdown_when_configured(make_app) -> None:
    app = make_app(settings=Settings(interval_seconds=300, reset_timer_after_manual_check=False))
    wait_for_check(app)
    app.countdown.remaining = 42

    app.manual_check()

    assert app.countdown.remaining == 42


def test_settings_window_saves_and_applies_values(make_app, dialogs, tmp_path) -> None:
    app = make_app()
    wait_for_check(app)

    app.open_settings()
    window = app.settings_window
    window.automatic_checking.set(0)
    window.interval.set("99999")
    window.confirm_exit.set(0)
    window.save()

    expected = Settings(automatic_checking=False, interval_seconds=3600, confirm_exit=False)
    assert app.settings == expected
    assert app.countdown.interval == 3600
    assert load_settings(tmp_path / "settings.json") == expected
    assert dialogs.kinds()[-1] == "showinfo"


def test_settings_window_warns_about_text_interval(make_app, dialogs) -> None:
    app = make_app()
    wait_for_check(app)

    app.open_settings()
    app.settings_window.interval.set("abc")
    app.settings_window.save()

    assert app.settings.interval_seconds == 300
    assert dialogs.kinds()[-2:] == ["showwarning", "showinfo"]


def test_failed_save_keeps_old_settings_in_memory(make_app, dialogs, monkeypatch) -> None:
    app = make_app(settings=Settings(interval_seconds=600))
    wait_for_check(app)

    def failing_save(*_: object) -> None:
        raise OSError("read-only")

    monkeypatch.setattr(app_module, "save_settings", failing_save)
    app.open_settings()
    app.settings_window.interval.set("1200")
    app.settings_window.save()

    assert app.settings.interval_seconds == 600
    assert app.countdown.interval == 600
    assert dialogs.kinds()[-1] == "showerror"
    assert app.settings_window.window.winfo_exists()


@pytest.mark.parametrize(("typed", "warned"), [("+900", False), ("1_000", True), ("²", True)])
def test_settings_window_and_file_agree_on_what_a_number_is(make_app, dialogs, typed, warned) -> None:
    app = make_app()
    wait_for_check(app)

    app.open_settings()
    app.settings_window.interval.set(typed)
    app.settings_window.save()

    assert ("showwarning" in dialogs.kinds()) is warned
    assert app.settings.interval_seconds == (300 if warned else 900)


class FakeAutostart:
    def __init__(self, enabled: bool = False, fail: bool = False) -> None:
        self.enabled = enabled
        self.fail = fail
        self.changes: list[bool] = []

    def is_enabled(self) -> bool:
        return self.enabled

    def enable(self) -> None:
        self._set(True)

    def disable(self) -> None:
        self._set(False)

    def _set(self, value: bool) -> None:
        if self.fail:
            raise OSError("access denied")
        self.enabled = value
        self.changes.append(value)


class TestAutostartOption:
    def test_checkbox_shows_the_state_of_the_system(self, make_app) -> None:
        app = make_app(system_autostart=FakeAutostart(enabled=True))
        wait_for_check(app)

        app.open_settings()

        assert app.settings_window.start_with_system.get() == 1

    def test_turning_it_on_and_off(self, make_app) -> None:
        system = FakeAutostart()
        app = make_app(system_autostart=system)
        wait_for_check(app)

        app.open_settings()
        app.settings_window.start_with_system.set(1)
        app.settings_window.save()
        app.open_settings()
        app.settings_window.start_with_system.set(0)
        app.settings_window.save()

        assert system.changes == [True, False]

    def test_unchanged_checkbox_does_not_touch_the_system(self, make_app) -> None:
        system = FakeAutostart(enabled=True)
        app = make_app(system_autostart=system)
        wait_for_check(app)

        app.open_settings()
        app.settings_window.save()

        assert system.changes == []

    def test_failure_is_reported_and_window_stays_open(self, make_app, dialogs) -> None:
        app = make_app(system_autostart=FakeAutostart(fail=True))
        wait_for_check(app)

        app.open_settings()
        app.settings_window.start_with_system.set(1)
        app.settings_window.save()

        assert dialogs.kinds()[-1] == "showerror"
        assert app.settings_window.window.winfo_exists()

    def test_defaults_turn_it_off(self, make_app) -> None:
        app = make_app(system_autostart=FakeAutostart(enabled=True))
        wait_for_check(app)

        app.open_settings()
        app.settings_window.set_defaults()

        assert app.settings_window.start_with_system.get() == 0

    def test_unsupported_system_disables_the_checkbox(self, make_app) -> None:
        app = make_app(system_autostart=None)
        wait_for_check(app)

        app.open_settings()

        assert app.settings_window.start_with_system_box.cget("state") == tk.DISABLED


def test_only_one_settings_window(make_app) -> None:
    app = make_app()
    app.open_settings()
    first = app.settings_window

    app.open_settings()

    assert app.settings_window is first


def test_quit_without_confirmation(make_app, dialogs, root) -> None:
    app = make_app(settings=Settings(confirm_exit=False))

    app.confirm_quit()

    assert "askokcancel" not in dialogs.kinds()
    assert not root.winfo_exists()


def test_unexpected_error_is_reported_as_failed_check(make_app, dialogs, monkeypatch) -> None:
    app = make_app()
    wait_for_check(app)
    assert app.status_label.cget("text") != "Check failed"

    def broken(*_: object) -> None:
        raise RuntimeError("bug")

    monkeypatch.setattr(app_module.scraper, "check_for_new_messages", broken)
    app.manual_check()
    pump_until(app.root, lambda: app._pending is None)

    assert app.status_label.cget("text") == "Check failed"
    assert dialogs.kinds()[-1] == "showerror"
