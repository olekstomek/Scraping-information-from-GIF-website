from pathlib import Path

import pytest

from check_gif.settings import (
    DEFAULT_INTERVAL_SECONDS,
    MAX_INTERVAL_SECONDS,
    MIN_INTERVAL_SECONDS,
    Settings,
    clamp_interval,
    load_settings,
    save_settings,
)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (600, 600),
        ("900", 900),
        (" 450 ", 450),
        (10, MIN_INTERVAL_SECONDS),
        (-5, MIN_INTERVAL_SECONDS),
        (99999, MAX_INTERVAL_SECONDS),
        ("abc", MIN_INTERVAL_SECONDS),
        ("", MIN_INTERVAL_SECONDS),
        (None, MIN_INTERVAL_SECONDS),
        ("12.5", MIN_INTERVAL_SECONDS),
    ],
)
def test_clamp_interval(value: object, expected: int) -> None:
    assert clamp_interval(value) == expected


def test_defaults_match_readme() -> None:
    assert Settings() == Settings(True, DEFAULT_INTERVAL_SECONDS, True, True)
    assert DEFAULT_INTERVAL_SECONDS == 600


def test_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "settings"
    settings = Settings(
        automatic_checking=False, interval_seconds=1200, reset_timer_after_manual_check=False, confirm_exit=True
    )

    save_settings(path, settings)

    assert path.read_text() == "0\n1200\n0\n1"
    assert load_settings(path) == settings


def test_reads_file_written_by_old_version(tmp_path: Path) -> None:
    path = tmp_path / "settings"
    path.write_text("1\n300\n1\n1")

    assert load_settings(path) == Settings(True, 300, True, True)


def test_out_of_range_interval_in_file_is_clamped(tmp_path: Path) -> None:
    path = tmp_path / "settings"
    path.write_text("1\n5\n1\n1")

    assert load_settings(path).interval_seconds == MIN_INTERVAL_SECONDS


def test_missing_file_is_created_with_defaults(tmp_path: Path) -> None:
    path = tmp_path / "settings"

    assert load_settings(path) == Settings()
    assert path.read_text() == "1\n600\n1\n1"


@pytest.mark.parametrize("content", ["", "1\n600", "x\n600\n1\n1", "1\nabc\n1\n1", "2\n600\n1\n1"])
def test_corrupted_file_is_replaced_with_defaults(tmp_path: Path, content: str) -> None:
    # Previously the app deleted the file and restarted itself with os.execv.
    path = tmp_path / "settings"
    path.write_text(content)

    assert load_settings(path) == Settings()
    assert path.read_text() == Settings().to_text()


def test_missing_directory_is_created(tmp_path: Path) -> None:
    path = tmp_path / "config" / "check_gif" / "settings"

    save_settings(path, Settings())

    assert load_settings(path) == Settings()


def test_unwritable_location_still_returns_defaults(tmp_path: Path) -> None:
    not_a_directory = tmp_path / "file"
    not_a_directory.write_text("")
    path = not_a_directory / "settings"

    assert load_settings(path) == Settings()
