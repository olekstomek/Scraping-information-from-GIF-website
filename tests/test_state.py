from datetime import date
from pathlib import Path

import pytest

from check_gif.scraper import LastSeen
from check_gif.state import load_last_seen, save_last_seen


def test_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "last_seen.json"

    save_last_seen(path, LastSeen(date(2026, 12, 10), 2))

    assert load_last_seen(path) == LastSeen(date(2026, 12, 10), 2)
    assert '"version": 1' in path.read_text(encoding="utf-8")


def test_missing_file_means_first_run(tmp_path: Path) -> None:
    assert load_last_seen(tmp_path / "last_seen.json") is None


@pytest.mark.parametrize(
    "content",
    [
        "",
        "not json",
        "[]",
        '{"latest_date": "2026-12-10", "count": 2}',
        '{"version": 2, "latest_date": "2026-12-10", "count": 2}',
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

    assert load_last_seen(path) is None
