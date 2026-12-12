"""Light / dark theme (sv-ttk) and the colours of the kinds of decision."""

import pytest

from check_gif import theme
from check_gif.register import DECISION_KINDS
from check_gif.theme import DARK, KIND_COLOURS, LIGHT, kind_tag, resolve

tk = pytest.importorskip("tkinter")


@pytest.mark.parametrize(
    ("choice", "system_dark", "expected"),
    [("light", True, LIGHT), ("dark", False, DARK), ("system", True, DARK), ("system", False, LIGHT)],
)
def test_resolve(choice: str, system_dark: bool, expected: str) -> None:
    assert resolve(choice, lambda: system_dark) == expected


def test_system_theme_that_cannot_be_read_is_light(monkeypatch: pytest.MonkeyPatch) -> None:
    import darkdetect

    def broken() -> bool:
        raise OSError("no gsettings")

    monkeypatch.setattr(darkdetect, "isDark", broken)

    assert theme.system_is_dark() is False


def test_every_known_kind_has_a_colour_in_both_modes() -> None:
    for mode in (LIGHT, DARK):
        assert set(KIND_COLOURS[mode]) == set(DECISION_KINDS)


@pytest.mark.parametrize(
    ("kinds", "expected"),
    [
        (("Wycofanie z obrotu",), "Wycofanie z obrotu"),
        (("ponowne  dopuszczenie do obrotu",), "Ponowne dopuszczenie do obrotu"),
        # Several kinds: the more serious one (first in KIND_COLOURS) gives the colour.
        (("Wstrzymanie reklam", "Wycofanie z obrotu"), "Wycofanie z obrotu"),
        (("A kind GIF adds later",), None),
        ((), None),
    ],
)
def test_kind_tag(kinds: tuple[str, ...], expected: str | None) -> None:
    assert kind_tag(kinds) == expected


@pytest.fixture
def interpreter(request):
    tk_interpreter = request.getfixturevalue("tk_interpreter")
    yield tk_interpreter
    for after_id in tk_interpreter.tk.splitlist(tk_interpreter.tk.call("after", "info")):
        tk_interpreter.after_cancel(after_id)


class TestTheme:
    def test_applies_sv_ttk_and_reports_changes(self, interpreter) -> None:
        changes: list[str] = []
        applied = theme.Theme(interpreter, changes.append, system_dark=lambda: False)

        applied.apply("dark")
        assert tk.ttk.Style(interpreter).theme_use() == "sun-valley-dark"
        applied.apply("light")
        applied.apply("light")  # no change, no call

        assert tk.ttk.Style(interpreter).theme_use() == "sun-valley-light"
        assert changes == [DARK, LIGHT]
        assert applied.kind_colour("Wycofanie z obrotu") == KIND_COLOURS[LIGHT]["Wycofanie z obrotu"]

    def test_system_choice_follows_a_change_of_the_system(self, interpreter, monkeypatch) -> None:
        monkeypatch.setattr(theme, "FOLLOW_SYSTEM_MS", 10)
        monkeypatch.setattr(theme, "ANSWER_POLL_MS", 10)
        dark = [False]
        changes: list[str] = []
        applied = theme.Theme(interpreter, changes.append, system_dark=lambda: dark[0])
        applied.apply("system")

        dark[0] = True
        for _ in range(50):
            interpreter.update()
            if changes[-1] == DARK:
                break
            interpreter.after(10)

        assert changes == [LIGHT, DARK]
        applied.stop()

    def test_system_is_asked_outside_the_tk_thread(self, interpreter, monkeypatch) -> None:
        """darkdetect may run gsettings and the portal needs D-Bus: a slow answer must not freeze Tk."""
        import threading
        import time

        monkeypatch.setattr(theme, "FOLLOW_SYSTEM_MS", 10)
        monkeypatch.setattr(theme, "ANSWER_POLL_MS", 10)
        threads: list[threading.Thread] = []
        release = threading.Event()

        def system_dark() -> bool:
            threads.append(threading.current_thread())
            if len(threads) > 1:  # the first call is apply()'s own
                release.wait(5)
            return True

        changes: list[str] = []
        applied = theme.Theme(interpreter, changes.append, system_dark=system_dark)
        applied.apply("system")
        assert changes == [DARK]

        deadline = time.monotonic() + 5
        while len(threads) < 2:
            assert time.monotonic() < deadline
            interpreter.update()  # Tk keeps running while the worker waits
            time.sleep(0.01)
        assert threads[1] is not threading.main_thread()
        release.set()
        applied.stop()

    def test_switching_to_a_fixed_choice_ignores_a_late_answer(self, interpreter, monkeypatch) -> None:
        monkeypatch.setattr(theme, "FOLLOW_SYSTEM_MS", 10)
        monkeypatch.setattr(theme, "ANSWER_POLL_MS", 10)
        changes: list[str] = []
        applied = theme.Theme(interpreter, changes.append, system_dark=lambda: True)
        applied.apply("system")
        applied.apply("light")
        for _ in range(20):
            interpreter.update()
            interpreter.after(10)

        assert changes == [DARK, LIGHT]
        assert applied._after is None

    def test_fixed_choice_does_not_ask_the_system(self, interpreter) -> None:
        def system_dark() -> bool:
            raise AssertionError("not to be called")

        applied = theme.Theme(interpreter, lambda _mode: None, system_dark=system_dark)
        applied.apply("dark")

        assert applied._after is None

    def test_fonts_the_system_lacks_get_the_default_family(self, interpreter) -> None:
        from tkinter import font

        theme.Theme(interpreter, lambda _mode: None).apply("light")

        families = {f.casefold() for f in font.families(interpreter)}
        for name in ("SunValleyBodyFont", "SunValleyBodyStrongFont", "SunValleySubtitleFont"):
            assert font.nametofont(name, root=interpreter).cget("family").casefold() in families
        strong = font.nametofont("SunValleyBodyStrongFont", root=interpreter)
        assert "Semibold" in strong.cget("family") or strong.cget("weight") == "bold"


@pytest.mark.parametrize(
    ("scheme", "darkdetect_dark", "expected"),
    [(1, False, True), (2, True, False), (0, True, True), (None, False, False)],
)
def test_linux_asks_the_desktop_portal_first(monkeypatch, scheme, darkdetect_dark, expected) -> None:
    import types

    monkeypatch.setattr(theme.sys, "platform", "linux")
    monkeypatch.setattr(theme, "portal_color_scheme", lambda: scheme)
    monkeypatch.setitem(__import__("sys").modules, "darkdetect", types.SimpleNamespace(isDark=lambda: darkdetect_dark))

    assert theme.system_is_dark() is expected


def test_portal_without_a_session_bus_gives_none(monkeypatch) -> None:
    monkeypatch.delenv("DBUS_SESSION_BUS_ADDRESS", raising=False)
    monkeypatch.setenv("DISPLAY", "")

    assert theme.portal_color_scheme() is None
