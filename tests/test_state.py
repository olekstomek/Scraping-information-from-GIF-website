from datetime import date
from pathlib import Path

import pytest

from check_gif.register import LastSeen, Seen
from check_gif.state import load_seen, save_seen


def test_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "last_seen.json"

    save_seen(path, Seen(frozenset({"B", "A"})))

    assert load_seen(path) == Seen(frozenset({"A", "B"}))
    assert '"version": 2' in path.read_text(encoding="utf-8")


def test_empty_set_round_trips(tmp_path: Path) -> None:
    path = tmp_path / "last_seen.json"

    save_seen(path, Seen(frozenset()))

    assert load_seen(path) == Seen(frozenset())


def test_missing_file_means_first_run(tmp_path: Path) -> None:
    assert load_seen(tmp_path / "last_seen.json") is None


def test_marker_of_the_html_version_is_read_for_migration(tmp_path: Path) -> None:
    path = tmp_path / "last_seen.json"
    path.write_text('{"version": 1, "latest_date": "2026-12-10", "count": 2}\n', encoding="utf-8")

    assert load_seen(path) == LastSeen(date(2026, 12, 10), 2)


@pytest.mark.parametrize(
    "content",
    [
        "",
        "not json",
        "[]",
        '{"seen": []}',
        '{"version": 3, "seen": []}',
        '{"version": 2}',
        '{"version": 2, "seen": "A"}',
        '{"version": 2, "seen": ["A", 1]}',
        '{"latest_date": "2026-12-10", "count": 2}',
        '{"version": 1, "latest_date": "10.12.2026", "count": 2}',
        '{"version": 1, "latest_date": "2026-12-10", "count": -1}',
        '{"version": 1, "latest_date": "2026-12-10", "count": "2"}',
        '{"version": 1, "latest_date": "2026-12-10"}',
        '{"version": 1, "latest_date": 20261210, "count": 2}',
    ],
)
def test_corrupted_file_means_first_run(tmp_path: Path, content: str) -> None:
    path = tmp_path / "last_seen.json"
    path.write_text(content, encoding="utf-8")

    assert load_seen(path) is None
