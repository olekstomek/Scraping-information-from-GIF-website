"""The look of the windows: the Sun Valley ttk theme (sv-ttk), light or dark.

The settings choose ``"light"``, ``"dark"`` or ``"system"``. With ``"system"`` the app asks the
operating system and follows a change made while it runs, checking every few seconds in a worker
thread (on Linux the answer may take a D-Bus call or a ``gsettings`` process, which must not
freeze the windows):

* Linux: the desktop portal's ``org.freedesktop.appearance color-scheme``, which GNOME, KDE and
  others give; where it has no preference or there is no portal, darkdetect (GNOME's settings),
* Windows and macOS: darkdetect (the Windows "app mode" in the registry...).

The colours of the kinds of decision in the main window are here too, one set per theme: the
same red that reads well on white is too dark on the dark background.
"""

from __future__ import annotations

import asyncio
import logging
import sys
import threading
import tkinter as tk
from collections.abc import Callable
from concurrent.futures import Future
from tkinter import font as tkfont

from check_gif.register import normalize_kind
from check_gif.settings import THEME_SYSTEM

log = logging.getLogger(__name__)

LIGHT = "light"
DARK = "dark"
# How often a "system" theme looks for a change of the system's setting, and how often it looks
# whether the answer has come from the worker thread.
FOLLOW_SYSTEM_MS = 10_000
ANSWER_POLL_MS = 100
# The longest a D-Bus call to the desktop portal may take.
PORTAL_TIMEOUT_S = 2.0
# org.freedesktop.appearance color-scheme: 0 = no preference, 1 = prefer dark, 2 = prefer light.
PORTAL_DARK, PORTAL_LIGHT = 1, 2

# Foreground of a decision in the main window's list, by kind (<PrzyczynaNazwa>).
# A decision with several kinds takes the colour of the first one listed here.
KIND_COLOURS: dict[str, dict[str, str]] = {
    LIGHT: {
        "Wycofanie z obrotu": "#c42b1c",
        "Zakaz wprowadzania": "#c42b1c",
        "Wstrzymanie w obrocie": "#b35900",
        "Ponowne dopuszczenie do obrotu": "#0f7b0f",
        "Wstrzymanie reklam": "#5c5c5c",
    },
    DARK: {
        "Wycofanie z obrotu": "#ff99a4",
        "Zakaz wprowadzania": "#ff99a4",
        "Wstrzymanie w obrocie": "#fcb867",
        "Ponowne dopuszczenie do obrotu": "#6ccb5f",
        "Wstrzymanie reklam": "#b5b5b5",
    },
}
# Status texts of the main window that have a colour of their own.
STATUS_COLOURS: dict[str, dict[str, str]] = {
    LIGHT: {"error": "#c42b1c", "busy": "#b35900", "ok": "#0f7b0f", "warning": "#b35900"},
    DARK: {"error": "#ff99a4", "busy": "#fcb867", "ok": "#6ccb5f", "warning": "#fcb867"},
}
_KIND_ORDER = tuple(KIND_COLOURS[LIGHT])


def kind_tag(kinds: tuple[str, ...]) -> str | None:
    """The kind whose colour a decision with these kinds gets, None for a kind without a colour."""
    normalized = {normalize_kind(kind) for kind in kinds}
    for kind in _KIND_ORDER:
        if normalize_kind(kind) in normalized:
            return kind
    return None


def portal_color_scheme() -> int | None:
    """The desktop portal's colour scheme (0, 1 = dark, 2 = light), None where it cannot be read."""
    try:
        from dbus_fast import Message, MessageType
        from dbus_fast.aio import MessageBus
    except ImportError:
        return None

    async def read() -> int | None:
        bus = await MessageBus().connect()
        try:
            reply = await bus.call(
                Message(
                    destination="org.freedesktop.portal.Desktop",
                    path="/org/freedesktop/portal/desktop",
                    interface="org.freedesktop.portal.Settings",
                    member="Read",
                    signature="ss",
                    body=["org.freedesktop.appearance", "color-scheme"],
                )
            )
        finally:
            bus.disconnect()
        if reply is None or reply.message_type != MessageType.METHOD_RETURN or not reply.body:
            return None
        value = reply.body[0]
        # "Read" wraps the value in a variant twice (in once in newer portals).
        while hasattr(value, "value"):
            value = value.value
        return value if isinstance(value, int) else None

    try:
        return asyncio.run(asyncio.wait_for(read(), PORTAL_TIMEOUT_S))
    except Exception as exc:  # no session bus, no portal, a timeout...
        log.debug("Cannot read the desktop portal's colour scheme: %s", exc)
        return None


def system_is_dark() -> bool:
    """True if the operating system uses a dark theme; False if it is light or cannot be told.

    May take a while (D-Bus, a gsettings process): call it outside Tk's thread where possible."""
    if sys.platform.startswith("linux"):
        scheme = portal_color_scheme()
        if scheme in (PORTAL_DARK, PORTAL_LIGHT):
            return scheme == PORTAL_DARK
    try:
        import darkdetect

        return bool(darkdetect.isDark())
    except Exception as exc:  # darkdetect runs e.g. gsettings; nothing here may stop the app
        log.debug("Cannot read the system theme: %s", exc)
        return False


def resolve(choice: str, system_dark: Callable[[], bool] = system_is_dark) -> str:
    """``"light"`` or ``"dark"`` for the setting ``choice`` (``"system"`` asks the system)."""
    if choice == THEME_SYSTEM:
        return DARK if system_dark() else LIGHT
    return DARK if choice == DARK else LIGHT


class Theme:
    """Applies the chosen theme to the whole Tk application and keeps following the system.

    ``on_change`` is called (in the Tk thread) every time the light/dark mode in use changes, so
    widgets with colours of their own (the list of decisions, status texts) can be recoloured.
    """

    def __init__(
        self,
        root: tk.Misc,
        on_change: Callable[[str], None],
        system_dark: Callable[[], bool] = system_is_dark,
    ) -> None:
        self.root = root
        self.on_change = on_change
        self.system_dark = system_dark
        self.choice = THEME_SYSTEM
        self.mode: str | None = None
        self._after: str | None = None
        # The system's answer being worked out in a worker thread.
        self._answer: Future[bool] | None = None

    def apply(self, choice: str) -> None:
        self.choice = choice
        self._set_mode(resolve(choice, self.system_dark))
        if self._after is not None:
            self.root.after_cancel(self._after)
            self._after = None
        self._answer = None
        if choice == THEME_SYSTEM:
            self._after = self.root.after(FOLLOW_SYSTEM_MS, self._follow_system)

    def _follow_system(self) -> None:
        """Asks the system in a worker thread, then waits for the answer without blocking Tk."""
        self._after = None
        if self.choice != THEME_SYSTEM:
            return
        answer: Future[bool] = Future()
        self._answer = answer

        def ask() -> None:
            try:
                answer.set_result(bool(self.system_dark()))
            except Exception as exc:
                answer.set_exception(exc)

        threading.Thread(target=ask, name="system-theme", daemon=True).start()
        self._after = self.root.after(ANSWER_POLL_MS, self._take_answer)

    def _take_answer(self) -> None:
        self._after = None
        answer = self._answer
        if answer is None or self.choice != THEME_SYSTEM:
            return
        if not answer.done():
            self._after = self.root.after(ANSWER_POLL_MS, self._take_answer)
            return
        self._answer = None
        if answer.exception() is None:
            self._set_mode(DARK if answer.result() else LIGHT)
        else:
            log.debug("Cannot read the system theme: %s", answer.exception())
        self._after = self.root.after(FOLLOW_SYSTEM_MS, self._follow_system)

    def _set_mode(self, mode: str) -> None:
        if mode == self.mode:
            return
        try:
            import sv_ttk

            # sv-ttk wants the tk.Tk itself; the app's main window may be a Toplevel (in tests).
            sv_ttk.set_theme(mode, root=self.root._root())
            use_available_fonts(self.root)
        except (ImportError, tk.TclError, RuntimeError) as exc:
            # The app still works with the default ttk look; the colours below follow the mode.
            log.warning("Cannot apply the %s theme: %s", mode, exc)
        self.mode = mode
        self.on_change(mode)

    def kind_colour(self, kind: str) -> str:
        return KIND_COLOURS[self.mode or LIGHT][kind]

    def status_colour(self, name: str) -> str:
        return STATUS_COLOURS[self.mode or LIGHT][name]

    def stop(self) -> None:
        if self._after is not None:
            self.root.after_cancel(self._after)
            self._after = None
        self._answer = None


def use_available_fonts(root: tk.Misc) -> None:
    """Give the theme's fonts a family this system has.

    sv-ttk asks for "Segoe UI Variable", which only Windows 11 has. Elsewhere (Windows 10, Linux)
    Tk would fall back to some font of its choice, on Linux even a small bitmap font without
    Polish letters, and the "Semibold" fonts would not be bold. They get the family of Tk's
    default font (Segoe UI on Windows, the desktop's sans-serif font on Linux) instead.
    """
    families = {family.casefold() for family in tkfont.families(root)}
    default = tkfont.nametofont("TkDefaultFont", root=root).actual("family")
    for name in tkfont.names(root):
        if not name.startswith("SunValley"):
            continue
        font = tkfont.nametofont(name, root=root)
        family = font.cget("family")
        if family.casefold() in families:
            continue
        bold = any(word in family for word in ("Semibold", "Bold"))
        font.configure(family=default, weight="bold" if bold else "normal")
