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
from pathlib import Path

import pytest

from tests.conftest import TODAY

tk = pytest.importorskip("tkinter")

from check_gif import app as app_module  # noqa: E402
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
        page: str = "register.xml",
        settings: Settings | None = None,
        last_seen: Seen | LastSeen | str | None = None,
        system_autostart: object = None,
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
        texts += [w.cget("text") for w in (item, *item.winfo_children()) if isinstance(w, tk.Label)]
    return "\n\n".join(texts)


def download_button(app: CheckGifApp, guid: str) -> tk.Button:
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
        assert all(b.cget("state") == tk.NORMAL and b.cget("text") == "Pobierz decyzję" for _, b in buttons)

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

        assert button.cget("state") == tk.DISABLED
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
    assert app.check_button.cget("state") == tk.DISABLED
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


class TestLanguage:
    def test_polish_by_default(self, make_app) -> None:
        app = make_app()
        wait_for_check(app)

        assert app.check_button.cget("text") == "Sprawdź nowe komunikaty"
        assert menu_labels(app) == ["Opcje", "O programie"]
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
        assert menu_labels(app) == ["Options", "About"]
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
