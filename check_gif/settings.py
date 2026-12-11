"""Loading, validating and saving user settings.

The on-disk format is kept compatible with the original application: a plain
text file with four lines, each holding an integer::

    1      automatic checking (1 = on, 0 = off)
    600    check interval in seconds
    1      reset the countdown after a manual check (1 = yes, 0 = continue)
    1      ask for confirmation before closing the application
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

MIN_INTERVAL_SECONDS = 300
MAX_INTERVAL_SECONDS = 3600
DEFAULT_INTERVAL_SECONDS = 600


def clamp_interval(value: object) -> int:
    """Return ``value`` as an int within [MIN_INTERVAL_SECONDS, MAX_INTERVAL_SECONDS].

    Anything that is not a whole number (e.g. text typed into the spinbox)
    falls back to the minimum, as documented in the README.
    """
    try:
        seconds = int(str(value).strip())
    except TypeError, ValueError:
        return MIN_INTERVAL_SECONDS
    return max(MIN_INTERVAL_SECONDS, min(MAX_INTERVAL_SECONDS, seconds))


@dataclass(slots=True)
class Settings:
    automatic_checking: bool = True
    interval_seconds: int = DEFAULT_INTERVAL_SECONDS
    reset_timer_after_manual_check: bool = True
    confirm_exit: bool = True

    def __post_init__(self) -> None:
        self.interval_seconds = clamp_interval(self.interval_seconds)

    def to_text(self) -> str:
        values = (
            int(self.automatic_checking),
            self.interval_seconds,
            int(self.reset_timer_after_manual_check),
            int(self.confirm_exit),
        )
        return "\n".join(str(v) for v in values)

    @classmethod
    def from_text(cls, text: str) -> Settings:
        """Parse the settings file content. Raises ValueError when it is corrupted."""
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if len(lines) < 4:
            raise ValueError(f"expected 4 settings, got {len(lines)}")
        flags = [_parse_flag(lines[i]) for i in (0, 2, 3)]
        return cls(
            automatic_checking=flags[0],
            interval_seconds=int(lines[1]),
            reset_timer_after_manual_check=flags[1],
            confirm_exit=flags[2],
        )


def _parse_flag(value: str) -> bool:
    if value not in {"0", "1"}:
        raise ValueError(f"expected 0 or 1, got {value!r}")
    return value == "1"


def save_settings(path: Path, settings: Settings) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(settings.to_text(), encoding="utf-8")


def load_settings(path: Path) -> Settings:
    """Load settings from ``path``.

    A missing or corrupted file is replaced with the defaults instead of
    restarting the whole process (which the original code did via ``os.execv``).
    """
    try:
        return Settings.from_text(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        log.info("Settings file %s not found, creating it with defaults", path)
    except (OSError, ValueError) as exc:
        log.warning("Settings file %s is corrupted (%s), restoring defaults", path, exc)

    settings = Settings()
    try:
        save_settings(path, settings)
    except OSError as exc:
        log.error("Cannot write settings file %s: %s", path, exc)
    return settings
