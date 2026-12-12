"""Loading, validating and saving user settings.

Settings are stored as JSON with a schema version, so the format can evolve::

    {
      "version": 5,
      "automatic_checking": true,
      "interval_seconds": 1800,
      "reset_timer_after_manual_check": true,
      "confirm_exit": true,
      "ignored_decision_kinds": ["Wstrzymanie reklam"],
      "language": "pl",
      "theme": "system",
      "check_for_updates": true
    }

``ignored_decision_kinds`` lists the kinds of decision (``<PrzyczynaNazwa>``) the user switched
off; it stores what is off rather than what is on, so a kind GIF adds later is reported.
Version 1 had no such field (everything was reported) and is migrated by adding an empty list.

``language`` is the language of the user interface (a code from ``check_gif.i18n.LANGUAGE_NAMES``).
Version 2 had no such field; it is migrated to Polish, the default since version 3 (before, the
program was in English only).

``theme`` is the look of the windows: ``"system"`` (light or dark, as the operating system is
set; the default), ``"light"`` or ``"dark"``. Version 3 had no such field and gets ``"system"``.

``check_for_updates``: whether the program asks GitHub, at start and once a day, if a newer
version has been released (see ``check_gif.updates``). Version 4 had no such field and gets true.

Versions before 2.1 kept a plain text file with four lines (1/0, seconds, 1/0,
1/0). Such a file is read once (:func:`Settings.from_legacy_text`) and migrated
to JSON in the user's config directory (see ``check_gif.paths``).
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterable
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any

from check_gif.i18n import DEFAULT_LANGUAGE, is_supported
from check_gif.register import DECISION_KINDS, normalize_kind
from check_gif.storage import atomic_write_text

log = logging.getLogger(__name__)

SCHEMA_VERSION = 5

MIN_INTERVAL_SECONDS = 300
MAX_INTERVAL_SECONDS = 3600
DEFAULT_INTERVAL_SECONDS = 1800  # 30 minutes

THEME_SYSTEM = "system"
THEMES = (THEME_SYSTEM, "light", "dark")

# Optional sign and ASCII digits only. int() alone would also accept "1_000" or
# full-width digits, while str.isdigit() accepts "²", which int() rejects.
_WHOLE_NUMBER = re.compile(r"[+-]?[0-9]+")


def parse_interval(value: object) -> tuple[int, bool]:
    """Return ``(seconds, is_number)``.

    ``seconds`` is ``value`` clamped to [MIN_INTERVAL_SECONDS, MAX_INTERVAL_SECONDS].
    Anything that is not a whole number (e.g. text typed into the spinbox) gives
    the minimum, as documented in the README, and ``is_number`` False. The settings
    window and the settings file use this one rule, so they cannot disagree.
    """
    text = str(value).strip() if isinstance(value, (int, str)) and not isinstance(value, bool) else ""
    if not _WHOLE_NUMBER.fullmatch(text):
        return MIN_INTERVAL_SECONDS, False
    return max(MIN_INTERVAL_SECONDS, min(MAX_INTERVAL_SECONDS, int(text))), True


def clamp_interval(value: object) -> int:
    """``value`` as seconds within the allowed range; see :func:`parse_interval`."""
    return parse_interval(value)[0]


class SettingsError(ValueError):
    """The settings file content is invalid."""


class NewerSettingsError(SettingsError):
    """The file was written by a newer version of the app; it must not be overwritten."""


@dataclass(slots=True)
class Settings:
    automatic_checking: bool = True
    interval_seconds: int = DEFAULT_INTERVAL_SECONDS
    reset_timer_after_manual_check: bool = True
    confirm_exit: bool = True
    # Kinds of decision not to notify about; empty = notify about everything.
    ignored_decision_kinds: tuple[str, ...] = ()
    language: str = DEFAULT_LANGUAGE
    theme: str = THEME_SYSTEM
    check_for_updates: bool = True

    def __post_init__(self) -> None:
        self.interval_seconds = clamp_interval(self.interval_seconds)
        if self.theme not in THEMES:
            self.theme = THEME_SYSTEM
        # E.g. a language a later version added and the user picked there: fall back to the default
        # instead of treating the whole file as corrupted.
        if not is_supported(self.language):
            self.language = DEFAULT_LANGUAGE
        # Sorted and without duplicates (ignoring case and spaces, like the filter) or blanks, so
        # equal choices compare and save equal; a known kind is stored with its own spelling.
        canonical = {normalize_kind(kind): kind for kind in DECISION_KINDS}
        unique: dict[str, str] = {}
        for kind in self.ignored_decision_kinds:
            if kind.strip():
                unique.setdefault(normalize_kind(kind), " ".join(kind.split()))
        self.ignored_decision_kinds = tuple(sorted(canonical.get(key, kind) for key, kind in unique.items()))

    # --- JSON (current format) ----------------------------------------------
    def to_json(self) -> str:
        data = asdict(self)
        data["ignored_decision_kinds"] = list(self.ignored_decision_kinds)
        return json.dumps({"version": SCHEMA_VERSION, **data}, indent=2, ensure_ascii=False) + "\n"

    @classmethod
    def from_json(cls, text: str) -> Settings:
        """Parse and validate the JSON settings. Raises SettingsError when the content is invalid.

        A missing field takes its default (a newer field added to an older file),
        a field with a wrong type makes the whole file invalid, unknown keys are ignored.
        """
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise SettingsError(f"not valid JSON: {exc}") from exc
        if not isinstance(data, dict):
            raise SettingsError("expected a JSON object")
        version = data.get("version")
        if not isinstance(version, int) or isinstance(version, bool) or version < 1:
            raise SettingsError(f"invalid schema version {version!r}")
        if version > SCHEMA_VERSION:
            raise NewerSettingsError(f"schema version {version} is newer than supported {SCHEMA_VERSION}")
        data = _migrate(data, version)

        values: dict[str, Any] = {}
        for field in fields(cls):
            if field.name not in data:
                continue
            value = data[field.name]
            if field.name == "interval_seconds":
                if isinstance(value, bool) or not isinstance(value, int):
                    raise SettingsError(f"interval_seconds must be a whole number, got {value!r}")
            elif field.name == "ignored_decision_kinds":
                if not isinstance(value, list) or not all(isinstance(kind, str) for kind in value):
                    raise SettingsError(f"ignored_decision_kinds must be a list of strings, got {value!r}")
                value = tuple(value)
            elif field.name in ("language", "theme"):
                if not isinstance(value, str):
                    raise SettingsError(f"{field.name} must be a text, got {value!r}")
            elif not isinstance(value, bool):
                raise SettingsError(f"{field.name} must be true or false, got {value!r}")
            values[field.name] = value
        return cls(**values)

    # --- legacy text format (before 2.1) ------------------------------------
    @classmethod
    def from_legacy_text(cls, text: str) -> Settings:
        """Parse the old four-line file. Raises SettingsError when it is corrupted."""
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if len(lines) < 4:
            raise SettingsError(f"expected 4 settings, got {len(lines)}")
        flags = [_parse_flag(lines[i]) for i in (0, 2, 3)]
        interval, is_number = parse_interval(lines[1])
        if not is_number:
            raise SettingsError(f"expected a whole number of seconds, got {lines[1]!r}")
        return cls(
            automatic_checking=flags[0],
            interval_seconds=interval,
            reset_timer_after_manual_check=flags[1],
            confirm_exit=flags[2],
        )


def _migrate(data: dict[str, Any], version: int) -> dict[str, Any]:
    """Upgrade ``data`` from ``version`` to SCHEMA_VERSION, one step at a time.

    To change the schema, bump SCHEMA_VERSION and add a step here.
    """
    data = dict(data)
    if version == 1:
        # Version 1 reported every kind of decision.
        data["ignored_decision_kinds"] = []
        version = 2
    if version == 2:
        # Version 2 had no language choice (the program was in English); Polish is the default now.
        data["language"] = DEFAULT_LANGUAGE
        version = 3
    if version == 3:
        # Version 3 had the classic Tk look only; the theme follows the system by default.
        data["theme"] = THEME_SYSTEM
        version = 4
    if version == 4:
        # Version 4 did not look for new versions of the program; it does by default now.
        data["check_for_updates"] = True
        version = 5
    return data


def _parse_flag(value: str) -> bool:
    if value not in {"0", "1"}:
        raise SettingsError(f"expected 0 or 1, got {value!r}")
    return value == "1"


def save_settings(path: Path, settings: Settings) -> None:
    # Atomic: a crash while saving must not leave a truncated file (which would reset everything to defaults).
    atomic_write_text(path, settings.to_json())


def load_settings(path: Path, legacy_paths: Iterable[Path] = ()) -> Settings:
    """Load settings from ``path``.

    * missing file: migrate the first readable old-format file from ``legacy_paths``
      (the old file is left untouched), otherwise create the file with defaults,
    * corrupted file: replace it with the defaults instead of restarting the whole
      process (which the original code did via ``os.execv``),
    * file from a newer app version: use the defaults but keep the file as it is.
    """
    try:
        return Settings.from_json(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        settings = _migrate_legacy(legacy_paths)
        if settings is None:
            log.info("Settings file %s not found, creating it with defaults", path)
            settings = Settings()
        else:
            log.info("Migrated settings to %s", path)
    except NewerSettingsError as exc:
        log.warning("Settings file %s: %s; using defaults without overwriting it", path, exc)
        return Settings()
    except (OSError, UnicodeDecodeError, SettingsError) as exc:
        log.warning("Settings file %s is corrupted (%s), restoring defaults", path, exc)
        settings = Settings()

    try:
        save_settings(path, settings)
    except OSError as exc:
        log.error("Cannot write settings file %s: %s", path, exc)
    return settings


def _migrate_legacy(legacy_paths: Iterable[Path]) -> Settings | None:
    for legacy in legacy_paths:
        try:
            settings = Settings.from_legacy_text(legacy.read_text(encoding="utf-8"))
        except FileNotFoundError:
            continue
        except (OSError, UnicodeDecodeError, SettingsError) as exc:
            log.warning("Old settings file %s cannot be migrated (%s), skipping it", legacy, exc)
            continue
        log.info("Found old settings file %s", legacy)
        return settings
    return None
