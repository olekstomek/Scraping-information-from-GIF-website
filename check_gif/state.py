"""Remembering which decisions the user has already been told about.

Stored as JSON next to the settings file (``last_seen.json``)::

    {"version": 2, "seen": ["0476A61D-C72D-4875-89A6-543C51A82B34", ...]}

``seen`` holds the keys (see ``register.Decision.key``) of every decision seen so far, also
of those no longer in the register: about 30 KB for the whole register, plus ~4 KB a year.

Version 1 (``{"version": 1, "latest_date": "2026-12-10", "count": 2}``) was written while the
app read the HTML page. It is still read, as a ``LastSeen``, so the first check after the update
reports only what is newer than it; the file is then saved as version 2.
"""

from __future__ import annotations

import json
import logging
from datetime import date
from pathlib import Path

from check_gif.register import LastSeen, Seen
from check_gif.storage import atomic_write_text

log = logging.getLogger(__name__)

SCHEMA_VERSION = 2


def load_seen(path: Path) -> Seen | LastSeen | None:
    """Return the stored marker, or None when there is none yet (first run) or it is unreadable."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        log.warning("Cannot read %s (%s), starting from scratch", path, exc)
        return None
    try:
        if not isinstance(data, dict):
            raise ValueError(f"unsupported content: {data!r}")
        match data.get("version"):
            case 2:
                keys = data["seen"]
                if not isinstance(keys, list) or not all(isinstance(key, str) for key in keys):
                    raise ValueError("'seen' must be a list of strings")
                return Seen(frozenset(keys))
            case 1:
                count = data["count"]
                if isinstance(count, bool) or not isinstance(count, int) or count < 0:
                    raise ValueError(f"invalid count {count!r}")
                return LastSeen(date.fromisoformat(data["latest_date"]), count)
            case version:
                raise ValueError(f"unsupported schema version {version!r}")
    except (KeyError, TypeError, ValueError) as exc:
        log.warning("File %s is corrupted (%s), starting from scratch", path, exc)
        return None


def save_seen(path: Path, seen: Seen) -> None:
    data = {"version": SCHEMA_VERSION, "seen": sorted(seen.keys)}
    atomic_write_text(path, json.dumps(data, indent=0) + "\n")
