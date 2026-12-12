"""The tray icon (Tk 9's own ``tk systray``) and its red dot."""

from pathlib import Path

import pytest

from check_gif import tray as tray_module
from check_gif.tray import DOT_COLOUR, Tray, badge_image, tk_has_systray

tk = pytest.importorskip("tkinter")

ICON = Path(tray_module.__file__).resolve().parent / "resources" / "tray.png"


def test_badge_adds_a_red_dot_in_the_bottom_right_corner(tk_interpreter) -> None:
    icon = tk.PhotoImage(master=tk_interpreter, file=str(ICON))

    badge = badge_image(tk_interpreter, icon)

    size = icon.width()
    assert (badge.width(), badge.height()) == (icon.width(), icon.height())
    centre = round(size * (1 - tray_module.DOT_RADIUS))
    assert "#{:02x}{:02x}{:02x}".format(*badge.get(centre, centre)[:3]) == DOT_COLOUR
    # The rest of the icon is untouched.
    assert badge.get(2, 2) == icon.get(2, 2)
    assert badge.get(size // 2, 2) == icon.get(size // 2, 2)


@pytest.fixture
def real_tray(tk_interpreter):
    if not tk_has_systray(tk_interpreter):
        pytest.skip("this Tk has no 'tk systray'")
    opened: list[str] = []
    menus: list[tk.Menu] = []

    def menu() -> tk.Menu:
        m = tk.Menu(tk_interpreter, tearoff=0)
        menus.append(m)
        return m

    icon = Tray.create(tk_interpreter, ICON, "RDG Checker", lambda: opened.append("open"), menu)
    assert icon is not None
    yield icon, opened
    icon.destroy()
    for m in menus:
        m.destroy()


class TestRealTray:
    def test_created_once_and_removed(self, real_tray, tk_interpreter) -> None:
        icon, _ = real_tray

        assert tk_interpreter.tk.call("tk", "systray", "exists")
        icon.destroy()
        assert not tk_interpreter.tk.call("tk", "systray", "exists")

    def test_badge_and_tooltip(self, real_tray, tk_interpreter) -> None:
        icon, _ = real_tray

        icon.set_badge(True)
        assert str(tk_interpreter.tk.call("tk", "systray", "configure", "-image")) == str(icon.badge)
        icon.set_tooltip("RDG Checker: 2 nowe decyzje")
        assert tk_interpreter.tk.call("tk", "systray", "configure", "-text") == "RDG Checker: 2 nowe decyzje"
        icon.set_badge(False)
        assert str(tk_interpreter.tk.call("tk", "systray", "configure", "-image")) == str(icon.icon)

    def test_left_click_command_opens_the_window(self, real_tray, tk_interpreter) -> None:
        icon, opened = real_tray

        tk_interpreter.tk.call(icon._commands[0])

        assert opened == ["open"]

    def test_is_shown_needs_a_tray_on_x11(self, real_tray, tk_interpreter) -> None:
        icon, _ = real_tray
        if tk_interpreter.tk.call("tk", "windowingsystem") != "x11":
            assert icon.is_shown()
        else:
            # A virtual display (Xvfb) has no tray to dock in.
            assert icon.is_shown() == bool(tk_interpreter.tk.call("._tray", "docked"))


def test_no_tray_without_tk_systray(tk_interpreter, monkeypatch) -> None:
    monkeypatch.setattr(tray_module, "tk_has_systray", lambda _root: False)

    assert Tray.create(tk_interpreter, ICON, "RDG Checker", lambda: None, lambda: None) is None


def test_failure_to_create_gives_no_tray(tk_interpreter, monkeypatch) -> None:
    def broken(*_args, **_kwargs):
        raise tk.TclError("no tray")

    monkeypatch.setattr(tray_module, "tk_has_systray", lambda _root: True)
    monkeypatch.setattr(Tray, "__init__", broken)

    assert Tray.create(tk_interpreter, ICON, "RDG Checker", lambda: None, lambda: None) is None
