from datetime import date, datetime

from check_gif.logic import MAX_LISTED, Countdown, day_counter, notification_text, should_notify, status_text
from check_gif.register import CheckResult, Decision, NewDecision, Product, Reason, Seen

TODAY = date(2026, 12, 10)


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


class TestNotificationText:
    def test_lists_decisions_newest_first_with_details_and_counter_underneath(self) -> None:
        result = result_with(
            new("Slow-Mag B6", 2, 2, kind="Wycofanie z obrotu", decision_number="71/WC/ZW/2026", holder="ETHIFARM"),
            new("A", 1, 2),
        )

        text = notification_text(result, TODAY)

        assert text == (
            "New decisions in the register of Główny Inspektorat Farmaceutyczny (GIF):\n"
            "\n"
            "• Slow-Mag B6\n"
            "   Wycofanie z obrotu · 71/WC/ZW/2026 · ETHIFARM\n"
            "   (2/2 today)\n"
            "\n"
            "• A\n"
            "   (1/2 today)\n"
            "\n"
            "Open the GIF register page?"
        )

    def test_every_entry_shows_when_the_check_found_it(self) -> None:
        result = CheckResult(NEW.new_decisions, NEW.seen, checked_at=datetime(2026, 12, 10, 7, 5))

        text = notification_text(result, TODAY)

        assert "• B\n   (2/2 today, found at 07:05)" in text
        assert "• A\n   (1/2 today, found at 07:05)" in text

    def test_missing_product(self) -> None:
        assert "• (no product name)\n   (1/1 today)" in notification_text(result_with(new("", 1, 1)), TODAY)

    def test_long_title_and_details_are_shortened(self) -> None:
        text = notification_text(result_with(new("x" * 500, 1, 1, holder="y" * 500)), TODAY)

        assert "x" * 199 + "…" in text
        assert "x" * 200 not in text
        assert "y" * 200 not in text
        assert "…\n   (1/1 today)" in text

    def test_long_list_is_cut(self) -> None:
        many = result_with(*(new(f"T{n}", n, 15) for n in range(15, 0, -1)))

        text = notification_text(many, TODAY)

        assert text.count("• ") == MAX_LISTED
        assert "… and 5 more." in text
        assert "T15" in text and "T5" not in text


def test_dialog_counts_days_from_the_check_not_from_the_clock() -> None:
    """A check at 23:59 whose dialog opens after midnight still says "today"."""
    result = CheckResult(
        (new("A", 1, 1),), Seen(frozenset({"A-1"})), checked_at=datetime(2026, 12, 10, 23, 59), today=TODAY
    )

    assert "(1/1 today, found at 23:59)" in notification_text(result)
