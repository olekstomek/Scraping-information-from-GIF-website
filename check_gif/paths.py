"""Where RDG Checker keeps its files.

Everything goes to the per-user config directory (``platformdirs``), the same
way most desktop apps do it, instead of next to the program, where Windows often
does not allow writing (e.g. ``C:\\Program Files``):

* Windows: ``%APPDATA%\\Check_GIF``
* Linux: ``~/.config/Check_GIF`` (``$XDG_CONFIG_HOME`` is respected)
* macOS: ``~/Library/Application Support/Check_GIF``

The directory keeps the program's old name, Check_GIF (until 2.4.0): renaming it would make an
existing installation start from scratch (default settings, every decision in the register
reported as new) and break going back to an older version. Nobody sees it except in the Help.

``CHECK_GIF_CONFIG_DIR`` overrides it, e.g. to keep a test run away from your real settings.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from platformdirs import user_config_dir

# The name of the config directory, not the name shown to the user (check_gif.APP_NAME).
CONFIG_DIR_NAME = "Check_GIF"
SETTINGS_FILE = "settings.json"
STATE_FILE = "last_seen.json"
UPDATES_FILE = "updates.json"

PROJECT_DIR = Path(__file__).resolve().parent.parent


def config_dir() -> Path:
    override = os.environ.get("CHECK_GIF_CONFIG_DIR")
    if override:
        return Path(override)
    # roaming=True: %APPDATA% (follows the user between machines), not %LOCALAPPDATA%.
    return Path(user_config_dir(CONFIG_DIR_NAME, appauthor=False, roaming=True))


def settings_path() -> Path:
    return config_dir() / SETTINGS_FILE


def state_path() -> Path:
    return config_dir() / STATE_FILE


def updates_path() -> Path:
    return config_dir() / UPDATES_FILE


def legacy_settings_paths() -> list[Path]:
    """Old-format (four-line text) settings files of versions before 2.1, most specific first."""
    paths = []
    if getattr(sys, "frozen", False):
        paths.append(Path(sys.executable).resolve().parent / "settings")  # next to the .exe
    if (PROJECT_DIR / "script.py").is_file():
        paths.append(PROJECT_DIR / "settings")  # source checkout, next to script.py
    # "pip install" of 2.0 used %APPDATA%\check_gif\settings or ~/.config/check_gif/settings.
    if sys.platform == "win32" and os.environ.get("APPDATA"):
        paths.append(Path(os.environ["APPDATA"]) / "check_gif" / "settings")
    else:
        paths.append(Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "check_gif" / "settings")
    return paths
