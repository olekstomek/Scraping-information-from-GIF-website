"""GUI tests: run the real Tk window against the local fake GIF server.

They need a display; on a headless machine run them with ``xvfb-run pytest``.
Without a display they are skipped.
"""

import contextlib
import gc
import re
import time
from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tests.conftest import TODAY
from tests.fake_github_server import RELEASE_PAGE, release
from tests.test_register import ALL_KEYS, ESOTKALENO, FLUCINAR, SLOW_MAG

tk = pytest.importorskip("tkinter")

import check_gif  # noqa: E402
from check_gif import app as app_module  # noqa: E402
from check_gif import i18n, updates  # noqa: E402
from check_gif.app import CheckGifApp  # noqa: E402
from check_gif.register import LastSeen, Seen  # noqa: E402
from check_gif.settings import Settings, load_settings, save_settings  # noqa: E402
from check_gif.state import load_seen, save_seen  # noqa: E402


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

    def open_url(url: str) -> bool:
        urls.append(url)
        return True

    monkeypatch.setattr(app_module.webbrowser, "open", open_url)
    return urls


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
def make_app(root, tmp_path: Path, fake_gif, fake_github, monkeypatch, dialogs) -> Callable[..., CheckGifApp]:
    # The app asks for date.today(); pin it to the date used by the fake server.
    class FixedDate(app_module.date):
        @classmethod
        def today(cls):
            return TODAY

    monkeypatch.setattr(app_module, "date", FixedDate)

    def factory(
        page: str = "register.xml",
        settings: Settings | None = None,
        last_seen: Seen | LastSeen | str | None = None,
        system_autostart: object = None,
        tray: object = None,
        toasts: object = None,
        start_hidden: bool = False,
        system_dark: Callable[[], bool] = lambda: False,
    ) -> CheckGifApp:
        settings_file = tmp_path / "settings.json"
        if settings is not None:
            save_settings(settings_file, settings)
        state_file = tmp_path / "last_seen.json"
        if isinstance(last_seen, Seen):
            save_seen(state_file, last_seen)
        elif last_seen is not None:  # a file left by an older version
            state_file.write_text(last_seen, encoding="utf-8")
        return CheckGifApp(
            root,
            settings_file,
            url=fake_gif.url(page),
            page_url="https://rdg.example/",
            system_autostart=system_autostart,
            tray=tray,
            toasts=toasts,
            start_hidden=start_hidden,
            system_dark=system_dark,
            updates_url=fake_github.url,
            updates_file=tmp_path / "updates.json",
        )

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


def listed(app: CheckGifApp) -> str:
    """The text of the "new decisions" window, "" if it is not open."""
    window = app.new_decisions_window
    if window is None or not window.window.winfo_exists():
        return ""
    texts = []
    for item in window.list_frame.winfo_children():
        texts += [w.cget("text") for w in (item, *item.winfo_children()) if w.winfo_class() in ("Label", "TLabel")]
    return "\n\n".join(texts)


def download_button(app: CheckGifApp, guid: str) -> tk.ttk.Button:
    (button,) = [b for d, b in app.new_decisions_window.download_buttons if d.key == guid]
    return button


def test_startup_check_lists_new_decisions_in_a_window(make_app, dialogs, opened_urls) -> None:
    app = make_app()

    wait_for_check(app)

    assert app.status_label.cget("text") == "3 nowe komunikaty na stronie GIF!"
    assert dialogs.kinds() == []
    assert opened_urls == []
    assert app.new_decisions_window.window.title() == "Nowe komunikaty GIF"
    message = listed(app)
    assert re.search(
        r"• Slow-Mag B6 535 mg \+ 5 mg, Tabletki dojelitowe\n"
        r"   Wycofanie z obrotu, Zakaz wprowadzania · 71/WC/ZW/2026 · ETHIFARM Sp\. z o\.o\. Spółka Komandytowa\n"
        r"   \(3/3 dzisiaj, znaleziono o \d\d:\d\d\)",
        message,
    )
    assert re.search(r"   Zakaz wprowadzania · 70/WC/ZW/2026 · .*\n   \(2/3 dzisiaj, znaleziono o \d\d:\d\d\)", message)
    assert re.search(r"   Wycofanie z obrotu · 70/WC/ZW/2026 · .*\n   \(1/3 dzisiaj, znaleziono o \d\d:\d\d\)", message)
    assert "FLUCINAR" not in message


class TestNewDecisionsWindow:
    SLOW_MAG = "EF4BFBD7-B5CD-45AD-871C-54B7291A83CA"

    def test_download_button_opens_the_decision_link(self, make_app, opened_urls) -> None:
        app = make_app()
        wait_for_check(app)

        download_button(app, self.SLOW_MAG).invoke()

        assert opened_urls == [f"https://rdg.ezdrowie.gov.pl/pobierz-decyzje/{self.SLOW_MAG}"]
        assert app.new_decisions_window.window.winfo_exists()  # several can be downloaded in a row

    def test_every_listed_decision_can_be_downloaded(self, make_app) -> None:
        app = make_app()
        wait_for_check(app)

        buttons = app.new_decisions_window.download_buttons
        assert len(buttons) == 3
        assert all(str(b.cget("state")) == tk.NORMAL and b.cget("text") == "Pobierz decyzję" for _, b in buttons)

    def test_open_register_page(self, make_app, opened_urls) -> None:
        app = make_app()
        wait_for_check(app)

        app.new_decisions_window.open_page_button.invoke()

        assert opened_urls == ["https://rdg.example/"]

    def test_link_outside_the_register_site_is_not_opened(self, make_app, opened_urls) -> None:
        app = make_app()
        wait_for_check(app)
        window = app.new_decisions_window
        new_decision = window.entries[0][0]
        evil = replace(new_decision.decision, link="http://rdg.ezdrowie.gov.pl.evil.example/pobierz-decyzje/x")
        window.entries[0] = (replace(new_decision, decision=evil), *window.entries[0][1:])

        window._rebuild()
        button = window.download_buttons[0][1]
        button.invoke()

        assert str(button.cget("state")) == tk.DISABLED
        assert opened_urls == []

    def test_decisions_of_a_later_check_are_added_on_top_of_the_open_window(self, make_app, fake_gif) -> None:
        app = make_app()
        wait_for_check(app)
        first_window = app.new_decisions_window
        # Forget one decision, as if it was published after the first check.
        app.seen = Seen(app.seen.keys - {self.SLOW_MAG})
        app.validators = None
        older = [n.decision.key for n, _, _ in first_window.entries if n.decision.key != self.SLOW_MAG]

        app.manual_check()
        pump_until(app.root, lambda: app._pending is None)

        assert app.new_decisions_window is first_window
        assert [n.decision.key for n, _, _ in first_window.entries] == [self.SLOW_MAG, *older]
        assert len(first_window.download_buttons) == 3

    def test_closed_window_is_opened_again_for_the_next_new_decisions(self, make_app) -> None:
        app = make_app()
        wait_for_check(app)
        app.new_decisions_window.close()
        app.seen = Seen(app.seen.keys - {self.SLOW_MAG})
        app.validators = None

        app.manual_check()
        pump_until(app.root, lambda: app._pending is None)

        assert [n.decision.key for n, _, _ in app.new_decisions_window.entries] == [self.SLOW_MAG]

    def test_long_list_is_cut(self, make_app) -> None:
        app = make_app()
        wait_for_check(app)
        window = app.new_decisions_window
        window.entries = window.entries * (app_module.MAX_LISTED // 3 + 2)

        window._rebuild()

        assert len(window.download_buttons) == app_module.MAX_LISTED
        assert f"… i jeszcze {len(window.entries) - app_module.MAX_LISTED} (" in listed(app)

    def test_more_than_ten_decisions_all_get_a_download_button(self, make_app) -> None:
        # After a long weekend the list scrolls instead of hiding decisions without a button.
        app = make_app()
        wait_for_check(app)
        window = app.new_decisions_window
        window.entries = window.entries * 5

        window._rebuild()

        assert len(window.download_buttons) == 15
        assert "… i " not in listed(app)

    def test_mouse_wheel_is_bound_to_this_window_only(self, make_app) -> None:
        app = make_app()
        wait_for_check(app)
        window = app.new_decisions_window

        for sequence in window.WHEEL_EVENTS:
            assert window.window.bind(sequence)
            assert not app.root.bind_all(sequence)


def test_the_same_messages_are_reported_only_once(make_app, dialogs, tmp_path) -> None:
    app = make_app()
    wait_for_check(app)
    assert len(load_seen(tmp_path / "last_seen.json").keys) == 6

    app.start_check(manual=False)
    pump_until(app.root, lambda: app._pending is None)
    app.manual_check()
    pump_until(app.root, lambda: app._pending is None)

    assert len(app.new_decisions_window.entries) == 3
    assert dialogs.kinds() == []
    assert app.status_label.cget("text") == "Brak nowych komunikatów"


def test_seen_messages_are_remembered_after_restart(make_app, dialogs) -> None:
    # last_seen.json as left on disk by the previous run, which reported today's decisions.
    first = make_app()
    wait_for_check(first)
    seen = first.seen
    first.new_decisions_window.close()

    app = make_app(last_seen=seen)
    wait_for_check(app)

    assert app.new_decisions_window is None
    assert app.status_label.cget("text") == "Brak nowych komunikatów"


def test_decisions_published_since_the_last_check_are_reported(make_app, dialogs) -> None:
    # The user has seen everything except yesterday's decision and one of today's.
    seen = Seen(
        frozenset(
            {
                "E28E709B-7DFD-444E-99B2-3FAB8F852773",
                "0476A61D-C72D-4875-89A6-543C51A82B34",
                "FA1E89D8-5FFD-4CD4-BA5E-246EAEDDDF65",
                "11111111-2222-3333-4444-555555555555",
            }
        )
    )
    app = make_app(last_seen=seen)
    wait_for_check(app)

    assert app.status_label.cget("text") == "2 nowe komunikaty na stronie GIF!"
    assert "(1/1 wczoraj" in listed(app)
    assert "Esotkaleno 5 mg, Tabletki" in listed(app)


def test_marker_of_the_html_version_is_migrated(make_app, dialogs, tmp_path) -> None:
    """After the update the first check reports only what is newer than the old marker."""
    app = make_app(last_seen='{"version": 1, "latest_date": "2026-12-10", "count": 2}\n')
    wait_for_check(app)

    assert app.status_label.cget("text") == "1 nowy komunikat na stronie GIF!"
    assert "Slow-Mag B6" in listed(app)
    assert load_seen(tmp_path / "last_seen.json") == app.seen
    assert len(app.seen.keys) == 6


def test_unchanged_register_is_not_downloaded_again(make_app, dialogs, fake_gif) -> None:
    app = make_app()
    wait_for_check(app)

    app.manual_check()
    pump_until(app.root, lambda: app._pending is None)

    assert fake_gif.requests[-1][1].get("If-None-Match") == app.validators.etag
    assert len(app.new_decisions_window.entries) == 3
    assert app.status_label.cget("text") == "Brak nowych komunikatów"


def test_failed_automatic_check_shows_status_without_dialog(make_app, dialogs) -> None:
    app = make_app(page="status/500")

    wait_for_check(app)

    assert app.status_label.cget("text") == "Sprawdzanie nie powiodło się"
    assert dialogs.kinds() == []


def test_failed_manual_check_shows_error_dialog(make_app, dialogs) -> None:
    app = make_app(page="maintenance.html")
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
    assert str(app.check_button.cget("state")) == tk.DISABLED
    assert "Sprawdzanie" in app.countdown_label.cget("text")


def test_disabled_automatic_checking_is_shown(make_app) -> None:
    app = make_app(settings=Settings(automatic_checking=False))
    wait_for_check(app)

    assert app.countdown_label.cget("text") == "Automatyczne sprawdzanie wyłączone"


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

    def upgrade(self) -> None:
        self.upgraded = True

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

    def test_defaults_set_30_minutes(self, make_app) -> None:
        app = make_app(settings=Settings(interval_seconds=600))
        wait_for_check(app)

        app.open_settings()
        app.settings_window.set_defaults()

        assert app.settings_window.interval.get() == "1800"
        assert app.settings.interval_seconds == 600  # applied only after "Save settings"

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

        assert str(app.settings_window.start_with_system_box.cget("state")) == tk.DISABLED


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
    assert app.status_label.cget("text") != "Sprawdzanie nie powiodło się"

    def broken(*_: object) -> None:
        raise RuntimeError("bug")

    monkeypatch.setattr(app_module.register, "check_for_new_messages", broken)
    app.manual_check()
    pump_until(app.root, lambda: app._pending is None)

    assert app.status_label.cget("text") == "Sprawdzanie nie powiodło się"
    assert dialogs.kinds()[-1] == "showerror"


class TestDecisionKinds:
    def test_ignored_kinds_are_not_reported(self, make_app, dialogs, tmp_path) -> None:
        app = make_app(settings=Settings(ignored_decision_kinds=("Zakaz wprowadzania",)))

        wait_for_check(app)

        # Slow-Mag has both kinds, so it is still reported; the ban-only entry of 70/WC/ZW is not.
        assert app.status_label.cget("text") == "2 nowe komunikaty na stronie GIF!"
        message = listed(app)
        assert "Slow-Mag" in message
        assert "Wycofanie z obrotu · 70/WC/ZW/2026" in message
        assert "\n   Zakaz wprowadzania · 70/WC/ZW/2026" not in message
        # The counter speaks only of the decisions of the wanted kinds: 2 today, not 3.
        assert "(2/2 dzisiaj" in message and "(1/2 dzisiaj" in message and "/3 dzisiaj" not in message
        assert len(load_seen(tmp_path / "last_seen.json").keys) == 6

    def test_ignored_decisions_are_remembered_and_not_reported_after_switching_on(
        self, make_app, dialogs, tmp_path
    ) -> None:
        first = make_app(settings=Settings(ignored_decision_kinds=("Wycofanie z obrotu", "Zakaz wprowadzania")))
        wait_for_check(first)
        assert first.new_decisions_window is None
        assert first.status_label.cget("text") == "Brak nowych komunikatów"

        app = make_app(settings=Settings(), last_seen=load_seen(tmp_path / "last_seen.json"))
        wait_for_check(app)

        assert app.new_decisions_window is None
        assert app.status_label.cget("text") == "Brak nowych komunikatów"

    def test_settings_window_saves_unticked_kinds(self, make_app, dialogs, tmp_path) -> None:
        app = make_app()
        wait_for_check(app)

        app.open_settings()
        window = app.settings_window
        assert list(window.notify_about) == list(app_module.register.DECISION_KINDS)
        assert all(variable.get() for variable in window.notify_about.values())
        window.notify_about["Wstrzymanie reklam"].set(0)
        window.notify_about["Ponowne dopuszczenie do obrotu"].set(0)
        window.save()

        expected = ("Ponowne dopuszczenie do obrotu", "Wstrzymanie reklam")
        assert app.settings.ignored_decision_kinds == expected
        assert load_settings(tmp_path / "settings.json").ignored_decision_kinds == expected

    def test_at_least_one_kind_must_be_ticked(self, make_app, dialogs, tmp_path) -> None:
        app = make_app()
        wait_for_check(app)

        app.open_settings()
        window = app.settings_window
        for variable in window.notify_about.values():
            variable.set(0)
        window.save()

        assert dialogs.kinds()[-1] == "showwarning"
        assert app.settings.ignored_decision_kinds == ()
        assert window.window.winfo_exists()

    def test_defaults_tick_every_kind(self, make_app) -> None:
        app = make_app(settings=Settings(ignored_decision_kinds=("Wstrzymanie reklam",)))
        wait_for_check(app)

        app.open_settings()
        window = app.settings_window
        assert window.notify_about["Wstrzymanie reklam"].get() == 0
        window.set_defaults()

        assert all(variable.get() for variable in window.notify_about.values())

    def test_kind_no_longer_known_can_be_switched_back_on(self, make_app, dialogs) -> None:
        app = make_app(settings=Settings(ignored_decision_kinds=("Stary rodzaj",)))
        wait_for_check(app)

        app.open_settings()
        window = app.settings_window
        assert window.notify_about["Stary rodzaj"].get() == 0
        window.notify_about["Stary rodzaj"].set(1)
        window.save()

        assert app.settings.ignored_decision_kinds == ()

    def test_no_filter_warning_when_every_kind_is_reported(self, make_app) -> None:
        app = make_app()
        wait_for_check(app)

        assert not app.filter_label.winfo_ismapped()

    def test_filter_warning_lists_the_reported_kinds(self, make_app) -> None:
        app = make_app(settings=Settings(ignored_decision_kinds=("Wstrzymanie reklam", "Zakaz wprowadzania")))
        wait_for_check(app)
        app.root.update()

        text = app.filter_label.cget("text")
        assert app.filter_label.winfo_ismapped()
        assert "nie wszystkie decyzje są zgłaszane" in text
        assert "Wycofanie z obrotu, Wstrzymanie w obrocie, Ponowne dopuszczenie do obrotu" in text
        assert "Wstrzymanie reklam" not in text and "Zakaz wprowadzania" not in text
        # The window grew so the warning is not cut off.
        assert app.root.winfo_height() >= app.root.winfo_reqheight()

    def test_filter_warning_follows_saved_settings(self, make_app, dialogs) -> None:
        app = make_app()
        wait_for_check(app)

        app.open_settings()
        app.settings_window.notify_about["Wstrzymanie reklam"].set(0)
        app.settings_window.save()
        app.root.update()
        assert app.filter_label.winfo_ismapped()
        assert "Wstrzymanie reklam" not in app.filter_label.cget("text")

        app.open_settings()
        app.settings_window.notify_about["Wstrzymanie reklam"].set(1)
        app.settings_window.save()
        app.root.update()
        assert not app.filter_label.winfo_ismapped()


def menu_labels(app: CheckGifApp) -> list[str]:
    # A menubar may start with a tear-off entry (it does with Tk 8.6, not with Tk 9), which has no label.
    menu = app.root.nametowidget(app.root.cget("menu"))
    last = menu.index(tk.END)
    entries = range(last + 1) if last is not None else ()
    return [menu.entrycget(i, "label") for i in entries if menu.type(i) != "tearoff"]


def cascade_menu(app: CheckGifApp, cascade: str) -> tk.Menu:
    menubar = app.root.nametowidget(app.root.cget("menu"))
    for i in range(menubar.index(tk.END) + 1):
        if menubar.type(i) == "cascade" and menubar.entrycget(i, "label") == cascade:
            return menubar.nametowidget(menubar.entrycget(i, "menu"))
    raise AssertionError(f"no menu {cascade!r}")


def command_indexes(menu: tk.Menu) -> list[int]:
    return [i for i in range(menu.index(tk.END) + 1) if menu.type(i) == "command"]


def submenu_labels(app: CheckGifApp, cascade: str) -> list[str]:
    menu = cascade_menu(app, cascade)
    return [menu.entrycget(i, "label") for i in command_indexes(menu)]


def invoke_menu(app: CheckGifApp, cascade: str, label: str) -> None:
    menu = cascade_menu(app, cascade)
    menu.invoke(next(i for i in command_indexes(menu) if menu.entrycget(i, "label") == label))


class TestHelpMenu:
    def test_help_menu_entries(self, make_app) -> None:
        app = make_app()

        assert submenu_labels(app, "Pomoc") == [
            "Jak korzystać z programu",
            "Zgłoś problem…",
            "Sprawdź aktualizacje…",
            "O programie",
        ]

    def test_report_a_problem_opens_the_github_issues(self, make_app, opened_urls) -> None:
        app = make_app()

        invoke_menu(app, "Pomoc", "Zgłoś problem…")

        assert opened_urls == ["https://github.com/olekstomek/Scraping-information-from-GIF-website/issues"]

    def test_help_window_describes_the_program(self, make_app, opened_urls, tmp_path) -> None:
        app = make_app()

        invoke_menu(app, "Pomoc", "Jak korzystać z programu")
        window = app.help_window
        text = window.content()

        assert window.window.title() == "Pomoc - jak korzystać z programu RDG Checker"
        for heading in ("Skąd pochodzą dane", "Ikona w zasobniku", "Rodzaje decyzji", "Uruchamianie razem z systemem"):
            assert heading in text
        assert "https://rdg.ezdrowie.gov.pl/Decision/DownloadPublicXml" in text
        # The numbers come from the program's settings, not from a copy in the text.
        assert "co 30 minut" in text
        assert "od 5 do 60 minut" in text
        assert str(tmp_path) in text
        # Read only.
        assert window.text.cget("state") == tk.DISABLED
        window.report_button.invoke()
        assert opened_urls == [app_module.ISSUES_URL]

    def test_help_window_is_opened_once(self, make_app) -> None:
        app = make_app()

        app.show_help()
        first = app.help_window
        app.show_help()
        assert app.help_window is first

        first.close_button.invoke()
        assert not first.window.winfo_exists()
        app.show_help()
        assert app.help_window is not first
        assert app.help_window.window.winfo_exists()

    def test_f1_opens_the_help_from_every_window(self, make_app, dialogs) -> None:
        app = make_app()
        wait_for_check(app)
        app.open_settings()
        app.show_help()
        app.about()

        # The binding is called directly: generating a key event needs the focus, unreliable on CI.
        windows = [app.root, app.settings_window.window, app.new_decisions_window.window]
        windows += [app.help_window.window, app.about_window.window]
        for window in windows:
            assert window.bind("<F1>"), window

    def test_url_is_shown_and_copied_when_no_browser_opens(self, make_app, dialogs, monkeypatch) -> None:
        app = make_app()
        monkeypatch.setattr(app_module.webbrowser, "open", lambda _url: False)

        invoke_menu(app, "Pomoc", "Zgłoś problem…")

        assert app.root.clipboard_get() == app_module.ISSUES_URL
        assert dialogs.kinds() == ["showinfo"]
        assert app_module.ISSUES_URL in dialogs.messages[0]

    def test_about_window_stays_in_place_when_the_language_changes(self, make_app, dialogs) -> None:
        app = make_app()
        app.about()
        window = app.about_window.window
        window.geometry("+40+50")
        window.update_idletasks()

        i18n.set_language("en")
        app.about_window.update_texts()
        window.update_idletasks()

        assert (window.winfo_x(), window.winfo_y()) == (40, 50)
        assert window.winfo_width() == app_module.AboutWindow.WIDTH

    def test_about_window(self, make_app, opened_urls) -> None:
        app = make_app()

        invoke_menu(app, "Pomoc", "O programie")
        window = app.about_window

        assert window.window.title() == "O programie RDG Checker"
        assert window.subtitle_label.cget("text") == "Rejestr Decyzji Głównego Inspektoratu Farmaceutycznego"
        assert window.version_label.cget("text") == f"Wersja {check_gif.__version__}"
        assert "co 30 minut" in window.features_label.cget("text")
        assert window.environment_label.cget("text").startswith("Python ")
        assert window.url_label.cget("text") == app_module.REPOSITORY_URL
        window.source_button.invoke()
        window.report_button.invoke()
        assert opened_urls == [app_module.REPOSITORY_URL, app_module.ISSUES_URL]

        app.about()
        assert app.about_window is window
        window.close_button.invoke()
        assert not window.window.winfo_exists()

    def test_open_help_and_about_follow_the_language(self, make_app, dialogs) -> None:
        app = make_app()
        app.show_help()
        app.about()

        app.open_settings()
        app.settings_window.language.set("en")
        app.settings_window.save()

        assert submenu_labels(app, "Help") == [
            "How to use the program",
            "Report a problem…",
            "Check for updates…",
            "About RDG Checker",
        ]
        assert app.help_window.window.title() == "Help - how to use RDG Checker"
        assert "Where the data comes from" in app.help_window.content()
        assert "every 30 minutes" in app.help_window.content()
        assert app.about_window.window.title() == "About RDG Checker"
        assert app.about_window.subtitle_label.cget("text") == (
            "Register of Decisions of the Chief Pharmaceutical Inspectorate"
        )
        assert app.about_window.version_label.cget("text") == f"Version {check_gif.__version__}"


class TestLanguage:
    def test_polish_by_default(self, make_app) -> None:
        app = make_app()
        wait_for_check(app)

        assert app.check_button.cget("text") == "Sprawdź nowe komunikaty"
        assert menu_labels(app) == ["Opcje", "Pomoc"]
        assert app.new_decisions_window.download_buttons[0][1].cget("text") == "Pobierz decyzję"
        # Polish decimal comma: "(30,00 min)".
        assert re.search(r"\(\d+,\d\d min\)$", app.countdown_label.cget("text"))

    def test_english_from_the_settings_file(self, make_app) -> None:
        app = make_app(settings=Settings(language="en"))
        wait_for_check(app)

        assert app.status_label.cget("text") == "3 new messages on GIF website!"
        assert app.check_button.cget("text") == "Check new communicates"
        assert app.new_decisions_window.window.title() == "New messages in GIF"
        assert "(3/3 today, found at" in listed(app)
        assert re.search(r"\(\d+\.\d\d minutes\)$", app.countdown_label.cget("text"))

    def test_saved_language_is_applied_at_once(self, make_app, dialogs, tmp_path) -> None:
        app = make_app()
        wait_for_check(app)
        decisions = app.new_decisions_window
        old_menu = app.root.cget("menu")

        app.open_settings()
        assert app.settings_window.language.get() == "pl"
        app.settings_window.language.set("en")
        app.settings_window.save()

        assert load_settings(tmp_path / "settings.json").language == "en"
        assert app.status_label.cget("text") == "3 new messages on GIF website!"
        assert app.check_button.cget("text") == "Check new communicates"
        assert app.last_check_label.cget("text").startswith("Last check new information: ")
        assert menu_labels(app) == ["Options", "Help"]
        # The menu in the old language is destroyed, not left behind in Tk.
        assert app.root.cget("menu") != old_menu
        assert not app.root.tk.call("winfo", "exists", old_menu)
        assert app.new_decisions_window is decisions
        assert decisions.window.title() == "New messages in GIF"
        assert decisions.open_page_button.cget("text") == "Open register page"
        assert all(b.cget("text") == "Download decision" for _, b in decisions.download_buttons)
        assert "(3/3 today, found at" in listed(app)
        assert dialogs.messages[-1] == "Settings saved."

    def test_failed_check_status_is_translated_too(self, make_app, dialogs) -> None:
        app = make_app(page="status/500")
        wait_for_check(app)
        assert app.status_label.cget("text") == "Sprawdzanie nie powiodło się"

        app.open_settings()
        app.settings_window.language.set("en")
        app.settings_window.save()

        assert app.status_label.cget("text") == "Check failed"

    def test_defaults_choose_polish(self, make_app) -> None:
        app = make_app(settings=Settings(language="en"))
        wait_for_check(app)

        app.open_settings()
        app.settings_window.set_defaults()

        assert app.settings_window.language.get() == "pl"
        assert app.settings.language == "en"  # applied only after "Save settings"


# --- tray icon, desktop notifications, list of recent decisions, theme -------------------------


class FakeTray:
    """Stands in for check_gif.tray.Tray (only one real tray icon may exist per Tk interpreter)."""

    def __init__(self, shown: bool = True) -> None:
        self.shown = shown
        self.badge = False
        self.tooltip = ""
        self.destroyed = False
        self.on_open: Callable[[], None] | None = None
        self.menu: Callable[[], tk.Menu] | None = None

    def factory(self, _root, _icon, tooltip, on_open, menu) -> FakeTray:
        self.tooltip, self.on_open, self.menu = tooltip, on_open, menu
        return self

    def is_shown(self) -> bool:
        return self.shown

    def set_badge(self, shown: bool) -> None:
        self.badge = shown

    def set_tooltip(self, text: str) -> None:
        self.tooltip = text

    def destroy(self) -> None:
        self.destroyed = True


class FakeToasts:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.sent: list[app_module.Toast] = []
        self.closed = False

    def factory(self, _root, _icon) -> FakeToasts:
        return self

    def send(self, toast, on_failed) -> None:
        self.sent.append(toast)
        if self.fail:
            on_failed(RuntimeError("no notification service"))

    def close(self) -> None:
        self.closed = True


ALL_BUT_SLOW_MAG = ALL_KEYS - {SLOW_MAG}


def button(toast, label: str) -> Callable[[], None]:
    return dict(toast.buttons)[label]


class TestNotifications:
    def test_new_decisions_are_announced_by_a_notification_instead_of_the_window(self, make_app) -> None:
        toasts = FakeToasts()
        app = make_app(toasts=toasts.factory)
        wait_for_check(app)

        (toast,) = toasts.sent
        assert toast.title == "3 nowe decyzje GIF"
        assert toast.message.startswith("• Slow-Mag B6 535 mg + 5 mg, Tabletki dojelitowe (Wycofanie z obrotu,")
        assert [label for label, _ in toast.buttons] == ["Pokaż listę", "Otwórz rejestr"]
        # The window is ready, but hidden until the user asks for it.
        window = app.new_decisions_window
        assert len(window.entries) == 3
        assert window.window.state() == "withdrawn"

    def test_show_list_button_and_click_open_the_window(self, make_app) -> None:
        toasts = FakeToasts()
        app = make_app(toasts=toasts.factory)
        wait_for_check(app)
        toast = toasts.sent[0]

        button(toast, "Pokaż listę")()
        assert app.new_decisions_window.window.state() == "normal"
        app.new_decisions_window.window.withdraw()
        toast.on_clicked()

        assert app.new_decisions_window.window.state() == "normal"

    def test_one_decision_can_be_downloaded_from_the_notification(self, make_app, opened_urls) -> None:
        toasts = FakeToasts()
        app = make_app(toasts=toasts.factory, last_seen=Seen(frozenset(ALL_BUT_SLOW_MAG)))
        wait_for_check(app)

        (toast,) = toasts.sent
        assert toast.title == "Nowa decyzja GIF"
        assert [label for label, _ in toast.buttons] == ["Pobierz decyzję", "Otwórz rejestr"]
        button(toast, "Pobierz decyzję")()
        button(toast, "Otwórz rejestr")()

        assert opened_urls == [f"https://rdg.ezdrowie.gov.pl/pobierz-decyzje/{SLOW_MAG}", "https://rdg.example/"]

    def test_window_opens_when_the_notification_fails(self, make_app) -> None:
        app = make_app(toasts=FakeToasts(fail=True).factory)
        wait_for_check(app)

        assert app.new_decisions_window.window.state() == "normal"

    def test_a_key_listed_twice_in_the_register_is_still_announced(self, make_app) -> None:
        toasts = FakeToasts()
        app = make_app(page="duplicate_key.xml", toasts=toasts.factory, last_seen=Seen(frozenset(ALL_BUT_SLOW_MAG)))
        wait_for_check(app)

        (toast,) = toasts.sent
        assert toast.title == "Nowa decyzja GIF"
        assert app.tree.get_children().count(SLOW_MAG) == 1

    def test_hidden_list_starts_again_once_the_user_has_looked(self, make_app) -> None:
        """The list kept hidden for the notification holds only what the user has not seen yet."""
        tray, toasts = FakeTray(), FakeToasts()
        app = make_app(tray=tray.factory, toasts=toasts.factory, start_hidden=True)
        wait_for_check(app)
        assert len(app.new_decisions_window.entries) == 3

        tray.on_open()  # the user looks at the main window instead

        assert app.new_decisions_window is None
        # A notification button of an older toast still opens something useful.
        button(toasts.sent[0], "Pokaż listę")()
        assert app.root.state() == "normal"

    def test_a_list_window_the_user_opened_is_kept(self, make_app) -> None:
        tray, toasts = FakeTray(), FakeToasts()
        app = make_app(tray=tray.factory, toasts=toasts.factory, start_hidden=True)
        wait_for_check(app)

        toasts.sent[0].on_clicked()
        tray.on_open()

        assert app.new_decisions_window.window.state() == "normal"

    def test_nothing_is_announced_when_nothing_is_new(self, make_app) -> None:
        toasts = FakeToasts()
        app = make_app(toasts=toasts.factory, last_seen=Seen(frozenset(ALL_KEYS)))
        wait_for_check(app)

        assert toasts.sent == []
        assert app.new_decisions_window is None


class TestTray:
    def test_new_decisions_put_a_dot_on_the_icon_until_the_window_is_shown(self, make_app) -> None:
        tray, toasts = FakeTray(), FakeToasts()
        app = make_app(tray=tray.factory, toasts=toasts.factory, start_hidden=True)
        wait_for_check(app)

        assert tray.badge
        assert tray.tooltip == "RDG Checker: 3 nowe decyzje"
        assert app.root.title() == "RDG Checker (3)"
        tray.on_open()

        assert not tray.badge
        assert tray.tooltip == "RDG Checker"
        assert app.root.title() == "RDG Checker"
        assert app.root.state() == "normal"

    def test_no_dot_when_the_user_is_at_the_main_window(self, make_app, monkeypatch) -> None:
        monkeypatch.setattr(CheckGifApp, "main_window_in_view", lambda self: True)
        tray, toasts = FakeTray(), FakeToasts()
        app = make_app(tray=tray.factory, toasts=toasts.factory)
        wait_for_check(app)

        assert len(toasts.sent) == 1
        assert not tray.badge
        assert app.root.title() == "RDG Checker"
        assert "new" in app.tree.item(SLOW_MAG, "tags")  # still in bold in the list

    def test_main_window_in_view_needs_a_shown_window(self, make_app) -> None:
        app = make_app(tray=FakeTray().factory, start_hidden=True)

        assert not app.main_window_in_view()

    def test_opening_the_list_from_the_notification_clears_the_dot(self, make_app) -> None:
        tray, toasts = FakeTray(), FakeToasts()
        app = make_app(tray=tray.factory, toasts=toasts.factory, start_hidden=True)
        wait_for_check(app)

        toasts.sent[0].on_clicked()

        assert not tray.badge

    def test_close_button_hides_the_window_into_the_tray(self, make_app, dialogs) -> None:
        tray, toasts = FakeTray(), FakeToasts()
        app = make_app(tray=tray.factory, toasts=toasts.factory, last_seen=Seen(frozenset(ALL_KEYS)))
        wait_for_check(app)

        app.close_window()
        app.close_window()

        assert app.root.winfo_exists()
        assert app.root.state() == "withdrawn"
        assert "askokcancel" not in dialogs.kinds()
        # Told once that the program keeps running.
        assert [t.title for t in toasts.sent] == ["RDG Checker działa dalej"]

    def test_close_button_quits_when_the_icon_is_not_shown(self, make_app, dialogs, root) -> None:
        tray = FakeTray(shown=False)
        app = make_app(tray=tray.factory)

        app.close_window()

        assert dialogs.kinds() == ["askokcancel"]
        assert not root.winfo_exists()
        assert tray.destroyed

    def test_close_button_quits_without_a_tray(self, make_app, dialogs, root) -> None:
        app = make_app(settings=Settings(confirm_exit=False))

        app.close_window()

        assert not root.winfo_exists()

    def test_start_in_the_tray(self, make_app) -> None:
        app = make_app(tray=FakeTray().factory, start_hidden=True)

        assert app.root.state() == "withdrawn"

    def test_start_in_the_tray_shows_the_window_if_no_tray_takes_the_icon(self, make_app, monkeypatch) -> None:
        monkeypatch.setattr(app_module, "DOCK_TIMEOUT_MS", 50)
        app = make_app(tray=FakeTray(shown=False).factory, start_hidden=True)
        assert app.root.state() == "withdrawn"

        pump_until(app.root, lambda: app.root.state() == "normal")

    def test_start_hidden_without_a_tray_shows_the_window(self, make_app) -> None:
        app = make_app(start_hidden=True)

        assert app.root.state() == "normal"

    def test_tray_menu(self, make_app, dialogs) -> None:
        tray = FakeTray()
        app = make_app(tray=tray.factory, settings=Settings(confirm_exit=False))
        wait_for_check(app)

        menu = tray.menu()
        labels = [menu.entrycget(i, "label") for i in range(menu.index(tk.END) + 1) if menu.type(i) != "separator"]

        assert labels == ["Pokaż okno", "Sprawdź teraz", "Ustawienia", "Zakończ"]
        menu.invoke(menu.index(tk.END))
        assert tray.destroyed

    def test_quit_removes_the_icon_and_stops_notifications(self, make_app) -> None:
        tray, toasts = FakeTray(), FakeToasts()
        app = make_app(tray=tray.factory, toasts=toasts.factory, settings=Settings(confirm_exit=False))

        app.confirm_quit()

        assert tray.destroyed and toasts.closed


class TestRecentDecisionsList:
    def rows(self, app: CheckGifApp) -> list[tuple[str, ...]]:
        return [tuple(app.tree.item(iid, "values")) for iid in app.tree.get_children()]

    def test_lists_the_newest_decisions_with_new_ones_in_bold(self, make_app) -> None:
        app = make_app()
        wait_for_check(app)

        rows = self.rows(app)
        assert rows[0] == (
            "2026-12-10",
            "Wycofanie z obrotu, Zakaz wprowadzania",
            "Slow-Mag B6 535 mg + 5 mg, Tabletki dojelitowe",
            "71/WC/ZW/2026",
        )
        assert len(rows) == 6
        assert "new" in app.tree.item(SLOW_MAG, "tags")
        assert "new" not in app.tree.item(FLUCINAR, "tags")

    def test_rows_are_coloured_by_kind(self, make_app) -> None:
        app = make_app()
        wait_for_check(app)

        assert "kind:Wycofanie z obrotu" in app.tree.item(SLOW_MAG, "tags")
        assert "kind:Wstrzymanie w obrocie" in app.tree.item(ESOTKALENO, "tags")
        assert str(app.tree.tag_configure("kind:Wycofanie z obrotu", "foreground")) == "#c42b1c"
        assert str(app.tree.tag_configure("kind:Ponowne dopuszczenie do obrotu", "foreground")) == "#0f7b0f"

    def test_download_the_selected_decision(self, make_app, opened_urls) -> None:
        app = make_app()
        wait_for_check(app)
        assert str(app.download_button.cget("state")) == tk.DISABLED

        app.tree.selection_set(SLOW_MAG)
        app.root.update()
        assert str(app.download_button.cget("state")) == tk.NORMAL
        app.download_button.invoke()
        app.open_page_button.invoke()

        assert opened_urls == [f"https://rdg.ezdrowie.gov.pl/pobierz-decyzje/{SLOW_MAG}", "https://rdg.example/"]

    def test_empty_until_the_first_successful_check(self, make_app) -> None:
        app = make_app(page="status/500")
        wait_for_check(app)

        assert self.rows(app) == []
        assert app.empty_label.winfo_ismapped()
        assert app.empty_label.cget("text") == "Lista pojawi się po pierwszym udanym sprawdzeniu."

    def test_unchanged_register_keeps_the_list(self, make_app, fake_gif) -> None:
        app = make_app()
        wait_for_check(app)
        before = self.rows(app)

        app.manual_check()  # HTTP 304 from the fake server: nothing downloaded
        pump_until(app.root, lambda: app._pending is None)

        assert self.rows(app) == before

    def test_switched_off_kinds_are_not_listed(self, make_app) -> None:
        app = make_app(settings=Settings(ignored_decision_kinds=("Wstrzymanie w obrocie",)))
        wait_for_check(app)

        assert not app.tree.exists(ESOTKALENO)

    def test_list_follows_a_change_of_the_kinds_without_a_new_check(self, make_app, dialogs) -> None:
        app = make_app(settings=Settings(ignored_decision_kinds=("Wstrzymanie w obrocie",)))
        wait_for_check(app)
        assert not app.tree.exists(ESOTKALENO)

        app.apply_settings(Settings(ignored_decision_kinds=("Wycofanie z obrotu",)))

        assert app.tree.exists(ESOTKALENO)
        assert not app.tree.exists(FLUCINAR)

    def test_column_headings_are_translated(self, make_app, dialogs) -> None:
        app = make_app()
        wait_for_check(app)
        assert app.tree.heading("kind", "text") == "Rodzaj decyzji"

        app.open_settings()
        app.settings_window.language.set("en")
        app.settings_window.save()

        assert app.tree.heading("kind", "text") == "Kind of decision"
        assert app.list_header.cget("text") == "Recent decisions in the register"


class TestThemeSetting:
    def test_system_theme_by_default(self, make_app) -> None:
        app = make_app(system_dark=lambda: True)

        assert app.theme.mode == "dark"
        assert tk.ttk.Style(app.root).theme_use() == "sun-valley-dark"
        assert str(app.tree.tag_configure("kind:Wycofanie z obrotu", "foreground")) == "#ff99a4"

    def test_saved_theme_is_applied_at_once(self, make_app, dialogs, tmp_path) -> None:
        app = make_app(system_dark=lambda: False)
        assert app.theme.mode == "light"

        app.open_settings()
        assert app.settings_window.theme.get() == "system"
        app.settings_window.theme.set("dark")
        app.settings_window.save()

        assert load_settings(tmp_path / "settings.json").theme == "dark"
        assert app.theme.mode == "dark"
        assert tk.ttk.Style(app.root).theme_use() == "sun-valley-dark"

    def test_settings_window_offers_three_themes(self, make_app) -> None:
        app = make_app()
        app.open_settings()

        def widgets(parent):
            for child in parent.winfo_children():
                yield child
                yield from widgets(child)

        texts = [w.cget("text") for w in widgets(app.settings_window.window) if w.winfo_class() == "TRadiobutton"]

        assert {"Jak w systemie", "Jasny", "Ciemny"} <= set(texts)

    def test_defaults_choose_the_system_theme(self, make_app) -> None:
        app = make_app(settings=Settings(theme="dark"))
        app.open_settings()

        app.settings_window.set_defaults()

        assert app.settings_window.theme.get() == "system"
        assert app.settings.theme == "dark"


def test_main_starts_in_the_tray_with_the_autostart_flag(monkeypatch) -> None:
    created: list[dict] = []

    class FakeTk:
        def mainloop(self) -> None:
            pass

    monkeypatch.setattr(app_module.tk, "Tk", FakeTk)
    monkeypatch.setattr(app_module, "CheckGifApp", lambda root, settings, **kwargs: created.append(kwargs))

    app_module.main(["--minimized"])
    app_module.main([])

    assert [c["start_hidden"] for c in created] == [True, False]


def test_old_autostart_entry_is_upgraded_at_start(make_app) -> None:
    entry = FakeAutostart(enabled=True)

    make_app(system_autostart=entry)

    assert entry.upgraded


class TestUpdateCheck:
    """New versions of the program, against the local imitation of GitHub's API."""

    @staticmethod
    def wait_for_update_check(app: CheckGifApp, fake_github, requests: int = 1) -> None:
        pump_until(app.root, lambda: len(fake_github.requests) >= requests and app._update_pending is None)

    @staticmethod
    def update_toasts(toasts: FakeToasts) -> list:
        return [toast for toast in toasts.sent if "RDG Checker" in toast.title]

    def test_new_version_is_announced_once_by_a_notification(
        self, make_app, fake_github, dialogs, opened_urls, tmp_path
    ) -> None:
        fake_github.respond(200, release("v9.1.0"))
        toasts = FakeToasts()
        app = make_app(toasts=toasts.factory, last_seen=Seen(frozenset(ALL_KEYS)))
        self.wait_for_update_check(app, fake_github)

        (toast,) = self.update_toasts(toasts)
        assert toast.title == "Dostępny RDG Checker 9.1.0"
        assert toast.message == f"Masz wersję {check_gif.__version__}. Nową pobierzesz ze strony wydania."
        button(toast, "Otwórz stronę wydania")()
        assert opened_urls == [RELEASE_PAGE.format(tag="v9.1.0")]
        assert dialogs.kinds() == []
        assert updates.load_notified_version(tmp_path / "updates.json") == (9, 1, 0)

        # The daily check finds the same version: not announced again.
        app._last_update_check -= timedelta(days=1, seconds=1)
        self.wait_for_update_check(app, fake_github, requests=2)
        assert len(self.update_toasts(toasts)) == 1

    def test_version_announced_before_is_not_announced_again_after_restart(
        self, make_app, fake_github, tmp_path
    ) -> None:
        updates.save_notified_version(tmp_path / "updates.json", (9, 1, 0))
        fake_github.respond(200, release("v9.1.0"))
        toasts = FakeToasts()
        app = make_app(toasts=toasts.factory, last_seen=Seen(frozenset(ALL_KEYS)))
        self.wait_for_update_check(app, fake_github)

        assert self.update_toasts(toasts) == []

    def test_a_still_newer_version_is_announced(self, make_app, fake_github, tmp_path) -> None:
        updates.save_notified_version(tmp_path / "updates.json", (9, 1, 0))
        fake_github.respond(200, release("v9.2.0"))
        toasts = FakeToasts()
        app = make_app(toasts=toasts.factory, last_seen=Seen(frozenset(ALL_KEYS)))
        self.wait_for_update_check(app, fake_github)

        assert [t.title for t in self.update_toasts(toasts)] == ["Dostępny RDG Checker 9.2.0"]

    @pytest.mark.parametrize("notifications", ["none", "failing"])
    def test_without_notifications_the_user_is_asked(
        self, make_app, fake_github, dialogs, opened_urls, notifications: str
    ) -> None:
        fake_github.respond(200, release("v9.1.0"))
        toasts = None if notifications == "none" else FakeToasts(fail=True).factory
        app = make_app(toasts=toasts, last_seen=Seen(frozenset(ALL_KEYS)))
        self.wait_for_update_check(app, fake_github)

        assert dialogs.calls == [("askyesno", "Aktualizacje")]
        assert "Dostępna jest nowa wersja RDG Checker: 9.1.0" in dialogs.messages[0]
        assert opened_urls == [RELEASE_PAGE.format(tag="v9.1.0")]

    @pytest.mark.parametrize(
        ("status", "body"),
        [(404, {"message": "Not Found"}), (500, {"message": "error"}), (200, release(f"v{check_gif.__version__}"))],
    )
    def test_automatic_check_says_nothing_unless_there_is_a_new_version(
        self, make_app, fake_github, dialogs, status: int, body: object
    ) -> None:
        fake_github.respond(status, body)
        toasts = FakeToasts()
        app = make_app(toasts=toasts.factory, last_seen=Seen(frozenset(ALL_KEYS)))
        self.wait_for_update_check(app, fake_github)
        wait_for_check(app)

        assert dialogs.kinds() == []
        assert toasts.sent == []

    def test_switched_off_github_is_not_asked(self, make_app, fake_github, dialogs) -> None:
        fake_github.respond(200, release("v9.1.0"))
        app = make_app(settings=Settings(check_for_updates=False))
        wait_for_check(app)
        pump_until(app.root, lambda: app.countdown.remaining < app.settings.interval_seconds - 1)

        assert fake_github.requests == []
        assert app._update_pending is None

    def test_menu_check_works_even_when_switched_off(self, make_app, fake_github, dialogs, opened_urls) -> None:
        fake_github.respond(200, release("v9.1.0"))
        app = make_app(settings=Settings(check_for_updates=False), last_seen=Seen(frozenset(ALL_KEYS)))

        invoke_menu(app, "Pomoc", "Sprawdź aktualizacje…")
        self.wait_for_update_check(app, fake_github)

        assert dialogs.calls == [("askyesno", "Aktualizacje")]
        assert opened_urls == [RELEASE_PAGE.format(tag="v9.1.0")]

    def test_menu_check_asks_even_about_a_version_announced_before(
        self, make_app, fake_github, dialogs, tmp_path
    ) -> None:
        updates.save_notified_version(tmp_path / "updates.json", (9, 1, 0))
        fake_github.respond(200, release("v9.1.0"))
        dialogs.answer_yes = False
        app = make_app(last_seen=Seen(frozenset(ALL_KEYS)))
        self.wait_for_update_check(app, fake_github)
        assert dialogs.kinds() == []

        invoke_menu(app, "Pomoc", "Sprawdź aktualizacje…")
        self.wait_for_update_check(app, fake_github, requests=2)

        assert dialogs.kinds() == ["askyesno"]

    @pytest.mark.parametrize(
        ("status", "body", "kind", "text"),
        [
            (200, release(f"v{check_gif.__version__}"), "showinfo", "Masz najnowszą wersję RDG Checker"),
            (200, release("v1.0.1"), "showinfo", "Masz najnowszą wersję RDG Checker"),
            (404, {"message": "Not Found"}, "showinfo", "nie wydano jeszcze żadnej wersji"),
            (500, {"message": "error"}, "showerror", "Nie można sprawdzić aktualizacji"),
        ],
    )
    def test_menu_check_always_answers(
        self, make_app, fake_github, dialogs, status: int, body: object, kind: str, text: str
    ) -> None:
        fake_github.respond(status, body)
        app = make_app(settings=Settings(check_for_updates=False), last_seen=Seen(frozenset(ALL_KEYS)))
        wait_for_check(app)

        invoke_menu(app, "Pomoc", "Sprawdź aktualizacje…")
        self.wait_for_update_check(app, fake_github)

        assert dialogs.calls == [(kind, "Aktualizacje")]
        assert text in dialogs.messages[0]

    def test_menu_check_during_the_automatic_one_waits_for_its_answer(self, make_app, fake_github, dialogs) -> None:
        fake_github.respond(404, {"message": "Not Found"})
        fake_github.delay = 0.5
        app = make_app(last_seen=Seen(frozenset(ALL_KEYS)))
        assert app._update_pending is not None

        invoke_menu(app, "Pomoc", "Sprawdź aktualizacje…")
        self.wait_for_update_check(app, fake_github)

        assert len(fake_github.requests) == 1
        assert dialogs.kinds() == ["showinfo"]

    def test_daily_check(self, make_app, fake_github) -> None:
        app = make_app(last_seen=Seen(frozenset(ALL_KEYS)))
        self.wait_for_update_check(app, fake_github)
        now = datetime.now()

        assert not app._update_check_due(now + timedelta(hours=23))
        assert app._update_check_due(now + timedelta(hours=24))
        # The clock was set back: ask rather than wait until it catches up.
        assert app._update_check_due(now - timedelta(minutes=1))

    def test_a_failed_check_is_tried_again_in_an_hour(self, make_app, fake_github, dialogs) -> None:
        """E.g. started with the system before the network was up: not a whole day without a check."""
        fake_github.respond(500, {"message": "error"})
        app = make_app(last_seen=Seen(frozenset(ALL_KEYS)))
        self.wait_for_update_check(app, fake_github)
        now = datetime.now()

        assert not app._update_check_due(now + timedelta(minutes=59))
        assert app._update_check_due(now + timedelta(hours=1))
        assert dialogs.kinds() == []

        # Once it works again, the next check is in a day.
        fake_github.respond(404, {"message": "Not Found"})
        app._last_update_check -= timedelta(hours=1, seconds=1)
        self.wait_for_update_check(app, fake_github, requests=2)
        now = datetime.now()
        assert not app._update_check_due(now + timedelta(hours=23))
        assert app._update_check_due(now + timedelta(hours=24))

    def test_the_error_message_is_short(self, make_app, fake_github, dialogs) -> None:
        app = make_app(settings=Settings(check_for_updates=False), last_seen=Seen(frozenset(ALL_KEYS)))
        wait_for_check(app)
        app.updates_url = "http://127.0.0.1:9/releases/latest"  # nothing listens there

        invoke_menu(app, "Pomoc", "Sprawdź aktualizacje…")
        pump_until(app.root, lambda: app._update_pending is None and dialogs.calls)

        assert dialogs.calls == [("showerror", "Aktualizacje")]
        assert dialogs.messages[0] == (
            "Nie można sprawdzić aktualizacji:\nBrak połączenia z GitHubem. Sprawdź połączenie z internetem."
        )

    def test_switched_off_during_the_check_says_nothing(self, make_app, fake_github, dialogs) -> None:
        fake_github.respond(200, release("v9.1.0"))
        fake_github.delay = 0.5
        toasts = FakeToasts()
        app = make_app(toasts=toasts.factory, last_seen=Seen(frozenset(ALL_KEYS)))
        assert app._update_pending is not None

        app.apply_settings(Settings(check_for_updates=False))
        self.wait_for_update_check(app, fake_github)

        assert self.update_toasts(toasts) == []
        assert dialogs.kinds() == []

    def test_question_waits_until_the_window_is_shown(self, make_app, fake_github, dialogs, opened_urls) -> None:
        """Without notifications and hidden in the tray: no dialog out of nowhere."""
        fake_github.respond(200, release("v9.1.0"))
        tray = FakeTray()
        app = make_app(tray=tray.factory, toasts=None, start_hidden=True, last_seen=Seen(frozenset(ALL_KEYS)))
        self.wait_for_update_check(app, fake_github)
        deadline = time.monotonic() + 1.5
        pump_until(app.root, lambda: time.monotonic() > deadline)  # a few ticks of the clock
        assert app.root.state() == "withdrawn"

        assert dialogs.kinds() == []
        tray.on_open()
        pump_until(app.root, lambda: dialogs.calls)

        assert dialogs.calls == [("askyesno", "Aktualizacje")]
        assert opened_urls == [RELEASE_PAGE.format(tag="v9.1.0")]

    def test_settings_window_switches_it_off(self, make_app, fake_github, dialogs, tmp_path) -> None:
        app = make_app()
        app.open_settings()
        assert app.settings_window.check_for_updates.get() == 1

        app.settings_window.check_for_updates.set(0)
        app.settings_window.save()

        assert app.settings.check_for_updates is False
        assert load_settings(tmp_path / "settings.json").check_for_updates is False

    def test_help_describes_it(self, make_app) -> None:
        app = make_app()
        app.show_help()

        assert "Nowe wersje" in app.help_window.content()
        assert "updates.json" in app.help_window.content()
