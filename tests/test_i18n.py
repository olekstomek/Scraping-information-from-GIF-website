import pytest

from check_gif import i18n
from check_gif.i18n import CATALOGS, LANGUAGE_NAMES, placeholders, plural_form, tr, tr_plural


def test_every_language_has_a_catalog_and_a_name() -> None:
    assert set(CATALOGS) == set(LANGUAGE_NAMES)
    assert i18n.DEFAULT_LANGUAGE == "pl"


@pytest.mark.parametrize("language", sorted(CATALOGS))
def test_catalogs_have_the_same_keys(language: str) -> None:
    english = CATALOGS["en"]
    catalog = CATALOGS[language]
    assert sorted(set(english) - set(catalog)) == [], "missing translations"
    assert sorted(set(catalog) - set(english)) == [], "keys unknown in English"


@pytest.mark.parametrize("language", sorted(CATALOGS))
def test_translations_use_the_same_placeholders(language: str) -> None:
    for key, text in CATALOGS["en"].items():
        assert placeholders(CATALOGS[language][key]) == placeholders(text), key


@pytest.mark.parametrize("language", sorted(CATALOGS))
def test_no_text_is_empty(language: str) -> None:
    assert [key for key, text in CATALOGS[language].items() if not text.strip()] == []


def test_every_plural_key_has_all_forms() -> None:
    bases = {key.rsplit(".", 1)[0] for key in CATALOGS["en"] if key.endswith((".one", ".few", ".many"))}
    for base in bases:
        assert {f"{base}.one", f"{base}.few", f"{base}.many"} <= set(CATALOGS["en"])


@pytest.mark.parametrize(
    ("count", "form"),
    [(1, "one"), (2, "few"), (4, "few"), (5, "many"), (11, "many"), (12, "many"), (14, "many"), (21, "many")]
    + [(22, "few"), (24, "few"), (25, "many"), (102, "few"), (112, "many"), (0, "many")],
)
def test_polish_plural(count: int, form: str) -> None:
    assert plural_form(count, "pl") == form


def test_english_plural() -> None:
    assert [plural_form(n, "en") for n in (0, 1, 2, 5, 22)] == ["many", "one", "many", "many", "many"]


def test_texts_follow_the_current_language() -> None:
    i18n.set_language("en")
    assert tr("menu.settings") == "Settings"
    assert tr_plural("status.new", 3) == "3 new messages on GIF website!"
    i18n.set_language("pl")
    assert tr("menu.settings") == "Ustawienia"
    assert tr_plural("status.new", 1) == "1 nowy komunikat na stronie GIF!"
    assert tr_plural("status.new", 3) == "3 nowe komunikaty na stronie GIF!"
    assert tr_plural("status.new", 5) == "5 nowych komunikatów na stronie GIF!"


def test_unknown_language_switches_to_the_default() -> None:
    i18n.set_language("de")
    assert i18n.get_language() == "pl"


def test_placeholders_are_filled_in() -> None:
    i18n.set_language("pl")
    assert tr("countdown.remaining", seconds=90, minutes=i18n.format_decimal(1.5)) == (
        "Do automatycznego sprawdzenia: 90 s (1,50 min)"
    )


def test_decimal_separator_follows_the_language() -> None:
    assert set(i18n.DECIMAL_SEPARATORS) == set(CATALOGS)
    i18n.set_language("pl")
    assert i18n.format_decimal(30) == "30,00"
    i18n.set_language("en")
    assert i18n.format_decimal(1.5) == "1.50"
