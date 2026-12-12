import json
from pathlib import Path

import pytest

from check_gif.settings import (
    DEFAULT_INTERVAL_SECONDS,
    MAX_INTERVAL_SECONDS,
    MIN_INTERVAL_SECONDS,
    SCHEMA_VERSION,
    Settings,
    clamp_interval,
    load_settings,
    parse_interval,
    save_settings,
)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (600, (600, True)),
        ("900", (900, True)),
        (" 450 ", (450, True)),
        ("+500", (500, True)),
        (10, (MIN_INTERVAL_SECONDS, True)),
        (-5, (MIN_INTERVAL_SECONDS, True)),
        ("-5", (MIN_INTERVAL_SECONDS, True)),
        (99999, (MAX_INTERVAL_SECONDS, True)),
        ("abc", (MIN_INTERVAL_SECONDS, False)),
        ("", (MIN_INTERVAL_SECONDS, False)),
        (None, (MIN_INTERVAL_SECONDS, False)),
        (True, (MIN_INTERVAL_SECONDS, False)),
        ("12.5", (MIN_INTERVAL_SECONDS, False)),
        # int() accepts these, str.isdigit() does not (or the other way round); both used to disagree.
        ("1_000", (MIN_INTERVAL_SECONDS, False)),
        ("²", (MIN_INTERVAL_SECONDS, False)),
        ("１２００", (MIN_INTERVAL_SECONDS, False)),
    ],
)
def test_parse_interval(value: object, expected: tuple[int, bool]) -> None:
    assert parse_interval(value) == expected
    assert clamp_interval(value) == expected[0]


def test_defaults_match_readme() -> None:
    assert Settings() == Settings(True, DEFAULT_INTERVAL_SECONDS, True, True)
    assert DEFAULT_INTERVAL_SECONDS == 1800


def test_round_trip_is_versioned_json(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    settings = Settings(
        automatic_checking=False, interval_seconds=1200, reset_timer_after_manual_check=False, confirm_exit=True
    )

    save_settings(path, settings)

    assert json.loads(path.read_text(encoding="utf-8")) == {
        "version": SCHEMA_VERSION,
        "automatic_checking": False,
        "interval_seconds": 1200,
        "reset_timer_after_manual_check": False,
        "confirm_exit": True,
        "ignored_decision_kinds": [],
        "language": "pl",
        "theme": "system",
        "check_for_updates": True,
    }
    assert load_settings(path) == settings


def test_missing_fields_take_defaults_and_unknown_keys_are_ignored(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    path.write_text('{"version": 1, "interval_seconds": 900, "colour": "dark"}', encoding="utf-8")

    assert load_settings(path) == Settings(interval_seconds=900)


def test_out_of_range_interval_in_file_is_clamped(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    path.write_text('{"version": 1, "interval_seconds": 5}', encoding="utf-8")

    assert load_settings(path).interval_seconds == MIN_INTERVAL_SECONDS


def test_saved_interval_is_kept_when_the_default_changes(tmp_path: Path) -> None:
    # The default went from 600 to 1800 seconds; a value the user already saved must stay.
    path = tmp_path / "settings.json"
    path.write_text(Settings(interval_seconds=600).to_json(), encoding="utf-8")

    assert load_settings(path).interval_seconds == 600
    assert json.loads(path.read_text(encoding="utf-8"))["interval_seconds"] == 600


def test_legacy_interval_is_kept_when_migrated(tmp_path: Path) -> None:
    legacy = tmp_path / "settings"
    legacy.write_text("1\n600\n1\n1", encoding="utf-8")

    assert load_settings(tmp_path / "settings.json", [legacy]).interval_seconds == 600


def test_file_without_interval_takes_the_default(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    path.write_text('{"version": 2, "automatic_checking": true}', encoding="utf-8")

    assert load_settings(path).interval_seconds == DEFAULT_INTERVAL_SECONDS == 1800


def test_missing_file_is_created_with_defaults(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"

    assert load_settings(path) == Settings()
    assert path.read_text(encoding="utf-8") == Settings().to_json()


@pytest.mark.parametrize(
    "content",
    [
        "",
        "1\n600\n1\n1",
        "[]",
        '{"automatic_checking": true}',
        '{"version": 0}',
        '{"version": "1"}',
        '{"version": 1, "automatic_checking": 1}',
        '{"version": 1, "interval_seconds": "600"}',
        '{"version": 1, "interval_seconds": true}',
        '{"version": 1, "confirm_exit": null}',
    ],
)
def test_corrupted_file_is_replaced_with_defaults(tmp_path: Path, content: str) -> None:
    # Previously the app deleted the file and restarted itself with os.execv.
    path = tmp_path / "settings.json"
    path.write_text(content, encoding="utf-8")

    assert load_settings(path) == Settings()
    assert path.read_text(encoding="utf-8") == Settings().to_json()


def test_file_from_newer_version_is_not_overwritten(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    newer = '{"version": 99, "automatic_checking": false}'
    path.write_text(newer, encoding="utf-8")

    assert load_settings(path) == Settings()
    assert path.read_text(encoding="utf-8") == newer


class TestLegacyMigration:
    def test_old_text_file_is_migrated_to_json_and_left_in_place(self, tmp_path: Path) -> None:
        legacy = tmp_path / "old" / "settings"
        legacy.parent.mkdir()
        legacy.write_text("0\n1200\n0\n1")
        path = tmp_path / "config" / "settings.json"

        settings = load_settings(path, [tmp_path / "missing", legacy])

        assert settings == Settings(False, 1200, False, True)
        assert load_settings(path) == settings
        assert legacy.read_text() == "0\n1200\n0\n1"

    def test_existing_json_wins_over_old_file(self, tmp_path: Path) -> None:
        legacy = tmp_path / "settings"
        legacy.write_text("0\n1200\n0\n1")
        path = tmp_path / "settings.json"
        save_settings(path, Settings(interval_seconds=900))

        assert load_settings(path, [legacy]) == Settings(interval_seconds=900)

    @pytest.mark.parametrize("content", ["", "1\n600", "x\n600\n1\n1", "1\nabc\n1\n1", "2\n600\n1\n1"])
    def test_corrupted_old_file_gives_defaults(self, tmp_path: Path, content: str) -> None:
        legacy = tmp_path / "settings"
        legacy.write_text(content)

        assert load_settings(tmp_path / "settings.json", [legacy]) == Settings()

    def test_old_interval_is_clamped(self, tmp_path: Path) -> None:
        legacy = tmp_path / "settings"
        legacy.write_text("1\n5\n1\n1")

        assert load_settings(tmp_path / "settings.json", [legacy]).interval_seconds == MIN_INTERVAL_SECONDS


def test_missing_directory_is_created(tmp_path: Path) -> None:
    path = tmp_path / "config" / "Check_GIF" / "settings.json"

    save_settings(path, Settings())

    assert load_settings(path) == Settings()


def test_unwritable_location_still_returns_defaults(tmp_path: Path) -> None:
    not_a_directory = tmp_path / "file"
    not_a_directory.write_text("")
    path = not_a_directory / "settings.json"

    assert load_settings(path) == Settings()


class TestIgnoredDecisionKinds:
    def test_default_is_to_notify_about_every_kind(self) -> None:
        assert Settings().ignored_decision_kinds == ()

    def test_round_trip_keeps_polish_names_readable(self, tmp_path: Path) -> None:
        path = tmp_path / "settings.json"
        settings = Settings(ignored_decision_kinds=("Wstrzymanie reklam", "Ponowne dopuszczenie do obrotu"))

        save_settings(path, settings)

        assert json.loads(path.read_text(encoding="utf-8"))["ignored_decision_kinds"] == [
            "Ponowne dopuszczenie do obrotu",
            "Wstrzymanie reklam",
        ]
        assert load_settings(path) == settings

    def test_kinds_are_deduplicated_sorted_and_trimmed(self) -> None:
        settings = Settings(
            ignored_decision_kinds=("Zakaz  wprowadzania ", "Wstrzymanie reklam", "Zakaz wprowadzania", " ")
        )

        assert settings.ignored_decision_kinds == ("Wstrzymanie reklam", "Zakaz wprowadzania")

    def test_kinds_differing_only_in_case_are_one_kind(self) -> None:
        settings = Settings(ignored_decision_kinds=("wstrzymanie REKLAM", "Wstrzymanie reklam", "stary Rodzaj"))

        # A known kind gets its own spelling; an unknown one keeps the first spelling seen.
        assert settings.ignored_decision_kinds == ("Wstrzymanie reklam", "stary Rodzaj")

    def test_non_ascii_is_written_as_is(self, tmp_path: Path) -> None:
        path = tmp_path / "settings.json"

        save_settings(path, Settings(ignored_decision_kinds=("Zażółć",)))

        assert '"Zażółć"' in path.read_text(encoding="utf-8")

    def test_version_1_file_is_migrated_to_notify_about_everything(self, tmp_path: Path) -> None:
        path = tmp_path / "settings.json"
        path.write_text('{"version": 1, "interval_seconds": 900, "confirm_exit": false}', encoding="utf-8")

        settings = load_settings(path)

        assert settings == Settings(interval_seconds=900, confirm_exit=False, ignored_decision_kinds=())
        save_settings(path, settings)
        assert json.loads(path.read_text(encoding="utf-8"))["version"] == SCHEMA_VERSION == 5

    @pytest.mark.parametrize(
        "value", ['"Wstrzymanie reklam"', "[1]", '{"Wstrzymanie reklam": true}', "null", '["ok", null]']
    )
    def test_wrong_type_makes_the_file_invalid(self, tmp_path: Path, value: str) -> None:
        path = tmp_path / "settings.json"
        path.write_text(f'{{"version": 2, "ignored_decision_kinds": {value}}}', encoding="utf-8")

        assert load_settings(path) == Settings()


class TestLanguage:
    def test_default_is_polish(self) -> None:
        assert Settings().language == "pl"

    def test_version_2_file_is_migrated_to_polish(self, tmp_path: Path) -> None:
        # Version 2 had no language: the program was in English. Polish is the default now.
        path = tmp_path / "settings.json"
        path.write_text(
            '{"version": 2, "interval_seconds": 900, "ignored_decision_kinds": ["Wstrzymanie reklam"]}',
            encoding="utf-8",
        )

        settings = load_settings(path)

        assert settings == Settings(interval_seconds=900, ignored_decision_kinds=("Wstrzymanie reklam",), language="pl")
        save_settings(path, settings)
        saved = json.loads(path.read_text(encoding="utf-8"))
        assert saved["version"] == SCHEMA_VERSION
        assert saved["language"] == "pl"

    def test_version_1_file_is_migrated_through_every_step(self, tmp_path: Path) -> None:
        path = tmp_path / "settings.json"
        path.write_text('{"version": 1, "confirm_exit": false}', encoding="utf-8")

        assert load_settings(path) == Settings(confirm_exit=False, ignored_decision_kinds=(), language="pl")

    def test_chosen_language_is_kept(self, tmp_path: Path) -> None:
        path = tmp_path / "settings.json"
        save_settings(path, Settings(language="en"))

        assert load_settings(path).language == "en"

    def test_unknown_language_falls_back_to_polish_without_losing_other_settings(self, tmp_path: Path) -> None:
        path = tmp_path / "settings.json"
        path.write_text('{"version": 3, "interval_seconds": 900, "language": "de"}', encoding="utf-8")

        assert load_settings(path) == Settings(interval_seconds=900, language="pl")

    @pytest.mark.parametrize("value", ["1", "null", "true", '["en"]'])
    def test_wrong_type_makes_the_file_invalid(self, tmp_path: Path, value: str) -> None:
        path = tmp_path / "settings.json"
        path.write_text(f'{{"version": 3, "interval_seconds": 900, "language": {value}}}', encoding="utf-8")

        assert load_settings(path) == Settings()


class TestTheme:
    def test_follows_the_system_by_default(self) -> None:
        assert Settings().theme == "system"

    def test_version_3_file_is_migrated_to_the_system_theme(self, tmp_path: Path) -> None:
        path = tmp_path / "settings.json"
        path.write_text('{"version": 3, "interval_seconds": 900, "language": "en"}', encoding="utf-8")

        settings = load_settings(path)

        assert settings == Settings(interval_seconds=900, language="en", theme="system")

    @pytest.mark.parametrize("theme", ["light", "dark", "system"])
    def test_chosen_theme_is_kept(self, tmp_path: Path, theme: str) -> None:
        path = tmp_path / "settings.json"
        save_settings(path, Settings(theme=theme))

        assert load_settings(path).theme == theme

    def test_unknown_theme_falls_back_to_system_without_losing_other_settings(self, tmp_path: Path) -> None:
        path = tmp_path / "settings.json"
        path.write_text('{"version": 4, "interval_seconds": 900, "theme": "sepia"}', encoding="utf-8")

        assert load_settings(path) == Settings(interval_seconds=900, theme="system")

    @pytest.mark.parametrize("value", ["1", "true", "null", '["dark"]'])
    def test_wrong_type_makes_the_file_invalid(self, tmp_path: Path, value: str) -> None:
        path = tmp_path / "settings.json"
        path.write_text(f'{{"version": 4, "interval_seconds": 900, "theme": {value}}}', encoding="utf-8")

        assert load_settings(path) == Settings()


class TestCheckForUpdates:
    def test_on_by_default(self) -> None:
        assert Settings().check_for_updates is True

    def test_version_4_file_is_migrated_to_checking(self, tmp_path: Path) -> None:
        path = tmp_path / "settings.json"
        path.write_text('{"version": 4, "interval_seconds": 900, "theme": "dark"}', encoding="utf-8")

        assert load_settings(path) == Settings(interval_seconds=900, theme="dark", check_for_updates=True)

    def test_switched_off_is_kept(self, tmp_path: Path) -> None:
        path = tmp_path / "settings.json"
        save_settings(path, Settings(check_for_updates=False))

        assert json.loads(path.read_text(encoding="utf-8"))["check_for_updates"] is False
        assert load_settings(path).check_for_updates is False

    @pytest.mark.parametrize("value", ["1", '"yes"', "null"])
    def test_wrong_type_makes_the_file_invalid(self, tmp_path: Path, value: str) -> None:
        path = tmp_path / "settings.json"
        path.write_text(f'{{"version": 5, "interval_seconds": 900, "check_for_updates": {value}}}', encoding="utf-8")

        assert load_settings(path) == Settings()
