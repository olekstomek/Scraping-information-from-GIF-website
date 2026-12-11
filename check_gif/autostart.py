"""Starting Check_GIF together with the operating system (per user, no admin rights).

* Windows: a value in ``HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\Run``,
* Linux and other XDG desktops (GNOME, KDE, XFCE...): ``~/.config/autostart/check_gif.desktop``,
* elsewhere (e.g. macOS): not supported, the option is disabled in the settings.

Whether autostart is on is always read from the system itself, never stored in
``settings.json``: if the user removes or disables the entry by hand (Task Manager >
Startup apps, GNOME Tweaks...), the settings window shows the truth. An entry that starts
another copy of the program (e.g. one moved elsewhere since) also counts as off, so
ticking the box again points it at this copy.

The entry starts the program with ``--minimized``: with a tray icon, it starts in the tray
instead of opening its window at every login. An entry written by a version without that flag
still counts as on, and :meth:`upgrade` rewrites it once with the flag.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Protocol

from check_gif.storage import atomic_write_text

APP_NAME = "Check_GIF"
DESKTOP_FILE = "check_gif.desktop"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
# Task Manager > Startup apps does not delete the Run value when the user disables it: it
# writes a REG_BINARY value of the same name here, whose first byte is odd (0x03, 0x07...)
# while the entry is disabled and even (0x02, 0x06...) while it is enabled.
STARTUP_APPROVED_KEY = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"

PROJECT_DIR = Path(__file__).resolve().parent.parent
MINIMIZED_FLAG = "--minimized"


def launch_command() -> list[str]:
    """The command that starts this very copy of the application."""
    # Not resolve(): in a virtual environment sys.executable is a symlink to the base
    # interpreter, which does not see the packages (lxml, requests...) installed in the venv.
    executable = Path(os.path.abspath(sys.executable))
    if getattr(sys, "frozen", False):  # PyInstaller .exe
        return [str(executable)]
    python = executable
    if sys.platform == "win32" and (pythonw := python.with_name("pythonw.exe")).is_file():
        python = pythonw  # no console window next to the app
    script = PROJECT_DIR / "script.py"
    if script.is_file():  # source checkout
        return [str(python), str(script)]
    return [str(python), "-m", "check_gif"]  # pip install


class Autostart(Protocol):
    def is_enabled(self) -> bool: ...
    def enable(self) -> None: ...
    def disable(self) -> None: ...
    def upgrade(self) -> None: ...


class WindowsAutostart:
    """``registry`` is the ``winreg`` module; tests pass a fake one instead."""

    def __init__(self, registry: Any, command: list[str], legacy_commands: tuple[list[str], ...] = ()) -> None:
        self.registry = registry
        self.command = subprocess.list2cmdline(command)
        self.legacy_commands = tuple(subprocess.list2cmdline(c) for c in legacy_commands)

    def is_enabled(self) -> bool:
        """On only if the Run value starts this copy and Task Manager has not disabled it."""
        command = self._query(RUN_KEY)
        accepted = {c.casefold() for c in (self.command, *self.legacy_commands)}
        if not isinstance(command, str) or command.strip().casefold() not in accepted:
            return False
        approved = self._query(STARTUP_APPROVED_KEY)
        return not (isinstance(approved, bytes) and approved and approved[0] & 1)

    def upgrade(self) -> None:
        """Rewrite an enabled entry of an older version (without --minimized) with the current command."""
        command = self._query(RUN_KEY)
        if isinstance(command, str) and command.strip().casefold() != self.command.casefold() and self.is_enabled():
            with self.registry.CreateKey(self.registry.HKEY_CURRENT_USER, RUN_KEY) as key:
                self.registry.SetValueEx(key, APP_NAME, 0, self.registry.REG_SZ, self.command)

    def enable(self) -> None:
        with self.registry.CreateKey(self.registry.HKEY_CURRENT_USER, RUN_KEY) as key:
            self.registry.SetValueEx(key, APP_NAME, 0, self.registry.REG_SZ, self.command)
        # Without this, an entry once disabled in Task Manager would stay disabled.
        self._delete(STARTUP_APPROVED_KEY)

    def disable(self) -> None:
        self._delete(RUN_KEY)
        self._delete(STARTUP_APPROVED_KEY)

    def _query(self, sub_key: str) -> Any:
        try:
            with self.registry.OpenKey(self.registry.HKEY_CURRENT_USER, sub_key) as key:
                return self.registry.QueryValueEx(key, APP_NAME)[0]
        except FileNotFoundError:
            return None

    def _delete(self, sub_key: str) -> None:
        try:
            with self.registry.OpenKey(self.registry.HKEY_CURRENT_USER, sub_key, 0, self.registry.KEY_SET_VALUE) as key:
                self.registry.DeleteValue(key, APP_NAME)
        except FileNotFoundError:
            pass  # already off


class XdgAutostart:
    """A desktop entry in ``autostart_dir`` (the XDG Autostart specification)."""

    def __init__(self, autostart_dir: Path, command: list[str], legacy_commands: tuple[list[str], ...] = ()) -> None:
        self.path = autostart_dir / DESKTOP_FILE
        self.command = command
        self.legacy_commands = legacy_commands

    def is_enabled(self) -> bool:
        return self._enabled_exec() in {desktop_exec(c) for c in (self.command, *self.legacy_commands)}

    def upgrade(self) -> None:
        """Rewrite an enabled entry of an older version (without --minimized) with the current command."""
        current = self._enabled_exec()
        if current is not None and current != desktop_exec(self.command) and self.is_enabled():
            self.enable()

    def _enabled_exec(self) -> str | None:
        """The Exec line of the entry, None if there is none or it is switched off."""
        try:
            content = self.path.read_text(encoding="utf-8")
        except OSError, UnicodeDecodeError:
            return None
        entries = {}
        for line in content.splitlines():
            key, sep, value = line.partition("=")
            if sep:
                entries.setdefault(key.strip(), value.strip())
        # A desktop entry switched off by the desktop environment's own settings stays in place.
        if entries.get("Hidden") == "true" or entries.get("X-GNOME-Autostart-enabled") == "false":
            return None
        # An entry that starts another copy of the program (e.g. moved since) does not count (is_enabled).
        return entries.get("Exec")

    def enable(self) -> None:
        atomic_write_text(
            self.path,
            "[Desktop Entry]\n"
            "Type=Application\n"
            f"Name={APP_NAME}\n"
            "Comment=Notifies about new announcements on the GIF website\n"
            f"Exec={desktop_exec(self.command)}\n"
            "Terminal=false\n"
            "X-GNOME-Autostart-enabled=true\n",
        )

    def disable(self) -> None:
        self.path.unlink(missing_ok=True)


def desktop_exec(command: list[str]) -> str:
    """Quote ``command`` for the ``Exec`` key of a desktop entry (Desktop Entry spec, "Exec key")."""
    quoted = []
    for arg in command:
        if arg and not any(c in arg for c in " \t\n\"'\\><~|&;$*?#()`%"):
            quoted.append(arg)
            continue
        escaped = "".join("\\" + c if c in '"`$\\' else c for c in arg).replace("%", "%%")
        quoted.append(f'"{escaped}"')
    # In a .desktop file a backslash itself is also an escape character of the string value.
    return " ".join(quoted).replace("\\", "\\\\")


def system_autostart() -> Autostart | None:
    """The autostart of this system, or None where it is not supported."""
    legacy = launch_command()
    command = [*legacy, MINIMIZED_FLAG]
    if sys.platform == "win32":
        import winreg

        return WindowsAutostart(winreg, command, (legacy,))
    if sys.platform.startswith(("linux", "freebsd", "openbsd", "netbsd")):
        config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        return XdgAutostart(config / "autostart", command, (legacy,))
    return None
