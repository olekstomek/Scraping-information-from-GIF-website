from datetime import date, datetime

import pytest

from check_gif import i18n
from check_gif.logic import (
    Countdown,
    day_counter,
    download_url,
    entry_text,
    filter_warning,
    should_notify,
    status_text,
    toast_text,
)
from check_gif.register import CheckResult, Decision, NewDecision, Product, Reason, Seen

TODAY = date(2026, 12, 10)


@pytest.fixture(autouse=True)
def english() -> None:
    """These tests check the English texts; test_i18n.py and the GUI tests cover Polish."""
    i18n.set_language("en")


def new(title: str, number: int, of_day: int, day: date = TODAY, **details: str) -> NewDecision:
    reason = Reason(details.get("kind", ""), (Product(title, holder=details.get("holder", "")),) if title else ())
    return NewDecision(
        Decision(f"{title}-{number}", day, details.get("decision_number", ""), (reason,)), number, of_day
    )


def result_with(*decisions: NewDecision) -> CheckResult:
    return CheckResult(new_decisions=decisions, seen=Seen(frozenset(n.decision.key for n in decisions)))


NEW = result_with(new("B", 2, 2), new("A", 1, 2))
NONE = CheckResult(new_decisions=(), seen=Seen(frozenset({"X"})))


class TestCountdown:
    def test_signals_check_when_time_runs_out_and_restarts(self) -> None:
        countdown = Countdown(3)

        assert [countdown.tick() for _ in range(7)] == [False, False, True, False, False, True, False]
        assert countdown.remaining == 2

    def test_reset(self) -> None:
        countdown = Countdown(300)
        for _ in range(100):
            countdown.tick()

        countdown.reset()

        assert countdown.remaining == 300

    def test_new_interval_is_used_after_next_check(self) -> None:
        countdown = Countdown(3)
        countdown.tick()
        countdown.interval = 10

        assert countdown.remaining == 2
        countdown.tick()
        assert countdown.tick() is True
        assert countdown.remaining == 10


def test_should_notify_only_about_unseen_messages() -> None:
    assert should_notify(NEW)
    assert not should_notify(NONE)


def test_status_text() -> None:
    assert status_text(NONE) == "No new messages"
    assert status_text(result_with(new("A", 1, 1))) == "1 new message on GIF website!"
    assert status_text(NEW) == "2 new messages on GIF website!"


class TestDayCounter:
    def test_today(self) -> None:
        assert day_counter(new("A", 2, 3), TODAY) == "(2/3 today)"

    def test_yesterday(self) -> None:
        assert day_counter(new("A", 1, 1, date(2026, 12, 9)), TODAY) == "(1/1 yesterday)"

    def test_with_time_of_the_check(self) -> None:
        found_at = datetime(2026, 12, 10, 18, 9, 42)

        assert day_counter(new("A", 2, 3), TODAY, found_at) == "(2/3 today, found at 18:09)"

    def test_older_day(self) -> None:
        assert day_counter(new("A", 1, 2, date(2026, 12, 5)), TODAY) == "(1/2 on 2026-12-05)"


class TestEntryText:
    def test_products_then_details_then_counter(self) -> None:
        entry = new("Slow-Mag B6", 2, 2, kind="Wycofanie z obrotu", decision_number="71/WC/ZW/2026", holder="ETHIFARM")

        assert entry_text(entry, TODAY) == (
            "• Slow-Mag B6\n   Wycofanie z obrotu · 71/WC/ZW/2026 · ETHIFARM\n   (2/2 today)"
        )

    def test_shows_when_the_check_found_it(self) -> None:
        assert entry_text(new("B", 2, 2), TODAY, datetime(2026, 12, 10, 7, 5)) == "• B\n   (2/2 today, found at 07:05)"

    def test_missing_product(self) -> None:
        assert entry_text(new("", 1, 1), TODAY) == "• (no product name)\n   (1/1 today)"

    def test_long_title_and_details_are_shortened(self) -> None:
        text = entry_text(new("x" * 500, 1, 1, holder="y" * 500), TODAY)

        assert "x" * 199 + "…" in text
        assert "x" * 200 not in text
        assert "y" * 200 not in text
        assert text.endswith("…\n   (1/1 today)")


def with_link(link: str) -> Decision:
    return Decision("k", TODAY, link=link)


class TestDownloadUrl:
    GOOD = "https://rdg.ezdrowie.gov.pl/pobierz-decyzje/EF4BFBD7-B5CD-45AD-871C-54B7291A83CA"

    def test_link_of_the_register(self) -> None:
        assert download_url(with_link(self.GOOD)) == self.GOOD
        assert download_url(with_link(f"  {self.GOOD}\n")) == self.GOOD
        assert download_url(with_link("HTTPS://RDG.ezdrowie.gov.pl:443/pobierz-decyzje/x?a=1")) is not None

    @pytest.mark.parametrize(
        "link",
        [
            "",
            "http://rdg.ezdrowie.gov.pl/pobierz-decyzje/x",
            "https://rdg.ezdrowie.gov.pl.evil.example/pobierz-decyzje/x",
            "https://evil.example/https://rdg.ezdrowie.gov.pl/",
            "https://ezdrowie.gov.pl/pobierz-decyzje/x",
            "https://user@rdg.ezdrowie.gov.pl/pobierz-decyzje/x",
            "https://rdg.ezdrowie.gov.pl:8443/pobierz-decyzje/x",
            "https://rdg.ezdrowie.gov.pl:99999/x",
            "https://rdg.ezdrowie.gov.pl/a b",
            "https://rdg.ezdrowie.gov.pl/a\x00",
            "file:///etc/passwd",
            "javascript:alert(1)",
            "//rdg.ezdrowie.gov.pl/pobierz-decyzje/x",
            "/pobierz-decyzje/x",
        ],
    )
    def test_anything_else_is_refused(self, link: str) -> None:
        assert download_url(with_link(link)) is None


def test_entry_counts_days_from_the_check_not_from_the_clock() -> None:
    """A check at 23:59 whose window opens after midnight still says "today"."""
    assert "(1/1 today, found at 23:59)" in entry_text(new("A", 1, 1), TODAY, datetime(2026, 12, 10, 23, 59))


class TestFilterWarning:
    def test_no_warning_without_filter(self) -> None:
        assert filter_warning(()) == ""

    def test_lists_the_reported_kinds_only(self) -> None:
        text = filter_warning(("Wstrzymanie reklam", "zakaz  WPROWADZANIA"))

        assert "not all decisions are reported" in text
        assert "Wycofanie z obrotu, Wstrzymanie w obrocie, Ponowne dopuszczenie do obrotu" in text
        assert "Wstrzymanie reklam" not in text and "Zakaz wprowadzania" not in text

    def test_only_an_unknown_kind_ignored_still_warns(self) -> None:
        text = filter_warning(("Stary rodzaj",))

        assert "Wstrzymanie reklam" in text


class TestPolish:
    @pytest.fixture(autouse=True)
    def polish(self) -> None:
        i18n.set_language("pl")

    def test_status_text(self) -> None:
        assert status_text(NONE) == "Brak nowych komunikatów"
        assert status_text(NEW) == "2 nowe komunikaty na stronie GIF!"

    def test_day_counter(self) -> None:
        found_at = datetime(2026, 12, 10, 18, 9)
        assert day_counter(new("A", 2, 3), TODAY, found_at) == "(2/3 dzisiaj, znaleziono o 18:09)"
        assert day_counter(new("A", 1, 1, date(2026, 12, 9)), TODAY) == "(1/1 wczoraj)"
        assert day_counter(new("A", 1, 2, date(2026, 12, 5)), TODAY) == "(1/2 z dnia 2026-12-05)"

    def test_missing_product(self) -> None:
        assert entry_text(new("", 1, 1), TODAY) == "• (brak nazwy produktu)\n   (1/1 dzisiaj)"

    def test_filter_warning_keeps_kind_names_from_the_register(self) -> None:
        text = filter_warning(("Wstrzymanie reklam",))
        assert text.startswith("⚠ Filtr: nie wszystkie decyzje są zgłaszane")
        assert "Wycofanie z obrotu, Wstrzymanie w obrocie, Zakaz wprowadzania, Ponowne dopuszczenie" in text


class TestToastText:
    def test_one_decision(self) -> None:
        result = CheckResult((new("Slow-Mag B6", 1, 1, kind="Wycofanie z obrotu"),), None)

        assert toast_text(result) == ("New GIF decision", "• Slow-Mag B6 (Wycofanie z obrotu)")

    def test_more_decisions_are_counted(self) -> None:
        result = CheckResult(tuple(new(f"P{i}", i, 5) for i in range(5, 0, -1)), None)

        title, message = toast_text(result)

        assert title == "5 new GIF decisions"
        assert message == "• P5\n• P4\n• P3\n… and 2 more"

    def test_polish_plural(self) -> None:
        i18n.set_language("pl")

        titles = [toast_text(CheckResult(tuple(new(f"P{i}", i, n) for i in range(n)), None))[0] for n in (1, 3, 5)]

        assert titles == ["Nowa decyzja GIF", "3 nowe decyzje GIF", "5 nowych decyzji GIF"]

    def test_decision_without_product(self) -> None:
        assert toast_text(CheckResult((new("", 1, 1),), None))[1] == "• (no product name)"
