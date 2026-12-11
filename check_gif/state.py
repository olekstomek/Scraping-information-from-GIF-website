"""Remembering the newest announcement the user has already been told about.

Stored as JSON next to the settings file (``last_seen.json``)::

    {"version": 1, "latest_date": "2026-12-10", "count": 2}

``latest_date`` is the publication date of the newest announcement already
reported and ``count`` how many announcements with that date were on the page.
"""

from __future__ import annotations

import json
import logging
from datetime import date
from pathlib import Path

from check_gif.scraper import LastSeen
from check_gif.storage import atomic_write_text

log = logging.getLogger(__name__)

SCHEMA_VERSION = 1


def load_last_seen(path: Path) -> LastSeen | None:
    """Return the stored marker, or None when there is none yet (first run) or it is unreadable."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        log.warning("Cannot read %s (%s), starting from scratch", path, exc)
        return None
    try:
        if not isinstance(data, dict) or data.get("version") != SCHEMA_VERSION:
            raise ValueError(f"unsupported content or schema version: {data!r}")
        count = data["count"]
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise ValueError(f"invalid count {count!r}")
        return LastSeen(date.fromisoformat(data["latest_date"]), count)
    except (KeyError, TypeError, ValueError) as exc:
        log.warning("File %s is corrupted (%s), starting from scratch", path, exc)
        return None


def save_last_seen(path: Path, seen: LastSeen) -> None:
    data = {"version": SCHEMA_VERSION, "latest_date": seen.latest_date.isoformat(), "count": seen.count}
    atomic_write_text(path, json.dumps(data) + "\n")
