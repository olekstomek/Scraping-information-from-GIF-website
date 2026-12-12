"""The icon of RDG Checker in the system tray (the notification area), with a red dot for new decisions.

Tk 9 has a tray icon of its own (``tk systray``): on Windows it is the notification area icon,
on Linux an XEmbed tray icon (shown by XFCE, MATE, Cinnamon, KDE's xembed proxy...; GNOME shows it
only with an extension such as "AppIndicator and KStatusNotifierItem Support"). No extra library
and no second event loop are needed: the clicks arrive in Tk's own loop.

Where there is no tray (Tk 8.6, macOS without a menu bar extra, a desktop without a tray) the
app keeps its window instead: :meth:`Tray.is_shown` tells whether hiding the window is safe,
because a hidden window without a visible icon could not be brought back.
"""

from __future__ import annotations

import contextlib
import logging
import tkinter as tk
from collections.abc import Callable
from pathlib import Path

log = logging.getLogger(__name__)

# The red dot in the bottom right corner of the icon (a fraction of the icon's size).
DOT_COLOUR = "#e81123"
DOT_OUTLINE = "#ffffff"
DOT_RADIUS = 0.25


def badge_image(master: tk.Misc, icon: tk.PhotoImage) -> tk.PhotoImage:
    """A copy of ``icon`` with a red dot (white outline) in the bottom right corner."""
    image = tk.PhotoImage(master=master, width=icon.width(), height=icon.height())
    image.tk.call(image, "copy", icon)
    size = min(icon.width(), icon.height())
    radius = max(2.0, size * DOT_RADIUS)
    cx = icon.width() - radius - 0.5
    cy = icon.height() - radius - 0.5
    for y in range(icon.height()):
        row: list[str] = []
        start = None
        for x in range(icon.width()):
            distance = ((x - cx) ** 2 + (y - cy) ** 2) ** 0.5
            colour = DOT_COLOUR if distance <= radius - 1 else DOT_OUTLINE if distance <= radius else None
            if colour is None:
                if row:
                    image.put("{" + " ".join(row) + "}", to=(start, y))
                    row = []
                continue
            if not row:
                start = x
            row.append(colour)
        if row:
            image.put("{" + " ".join(row) + "}", to=(start, y))
    return image


def tk_has_systray(root: tk.Misc) -> bool:
    """True if this Tk has ``tk systray`` (Tk 8.7 / 9.0 and later)."""
    try:
        root.tk.call("tk", "systray", "exists")
    except tk.TclError:
        return False
    return True


class Tray:
    """The tray icon. Left click calls ``on_open``; right click shows ``menu``.

    Only one tray icon can exist in a Tk interpreter: call :meth:`destroy` before creating another.
    """

    def __init__(
        self,
        root: tk.Misc,
        icon_file: Path,
        tooltip: str,
        on_open: Callable[[], None],
        menu: Callable[[], tk.Menu],
    ) -> None:
        self.root = root
        self.menu = menu
        self.icon = tk.PhotoImage(master=root, file=str(icon_file))
        self.badge = badge_image(root, self.icon)
        self.has_badge = False
        self.tooltip = tooltip
        self._commands = [root.register(on_open), root.register(self._show_menu)]
        root.tk.call(
            "tk",
            "systray",
            "create",
            "-image",
            self.icon,
            "-text",
            tooltip,
            "-button1",
            self._commands[0],
            "-button3",
            self._commands[1],
        )

    @classmethod
    def create(cls, root: tk.Misc, icon_file: Path, tooltip: str, on_open, menu) -> Tray | None:
        """The tray icon, or None where this Tk has no tray support or it cannot be created."""
        if not tk_has_systray(root):
            log.info("No tray icon: Tk %s has no 'tk systray'", root.tk.call("info", "patchlevel"))
            return None
        try:
            return cls(root, icon_file, tooltip, on_open, menu)
        except tk.TclError as exc:
            log.warning("Cannot create the tray icon: %s", exc)
            return None

    def is_shown(self) -> bool:
        """Whether the icon is really in a tray now, so the user can get the window back from it.

        On X11 the icon waits for a tray to dock in (there may be none, e.g. GNOME without an
        extension, or the panel may start after the app); elsewhere it always has a place.
        """
        try:
            if self.root.tk.call("tk", "windowingsystem") != "x11":
                return bool(self.root.tk.call("tk", "systray", "exists"))
            return bool(self.root.tk.call("._tray", "docked"))
        except tk.TclError:
            return False

    def set_badge(self, shown: bool) -> None:
        if shown == self.has_badge:
            return
        self.has_badge = shown
        self._configure("-image", self.badge if shown else self.icon)

    def set_tooltip(self, text: str) -> None:
        if text != self.tooltip:
            self.tooltip = text
            self._configure("-text", text)

    def _configure(self, option: str, value: object) -> None:
        try:
            self.root.tk.call("tk", "systray", "configure", option, value)
        except tk.TclError as exc:
            log.warning("Cannot change the tray icon: %s", exc)

    def _show_menu(self) -> None:
        menu = self.menu()
        x, y = self.root.winfo_pointerxy()
        try:
            menu.tk_popup(x, y)
        finally:
            menu.grab_release()

    def destroy(self) -> None:
        try:
            if self.root.tk.call("tk", "systray", "exists"):
                self.root.tk.call("tk", "systray", "destroy")
        except tk.TclError as exc:
            log.debug("Cannot remove the tray icon: %s", exc)
        for name in self._commands:
            with contextlib.suppress(tk.TclError):
                self.root.deletecommand(name)
        self._commands = []
