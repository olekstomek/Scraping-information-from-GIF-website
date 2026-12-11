from datetime import date

from check_gif.logic import Countdown, should_notify, status_text
from check_gif.scraper import CheckResult, LastSeen

TODAY = date(2026, 12, 10)
NEW = CheckResult(new_messages=2, newest=LastSeen(TODAY, 2))
NONE = CheckResult(new_messages=0, newest=LastSeen(date(2026, 12, 9), 1))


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
    assert status_text(CheckResult(1, LastSeen(TODAY, 1))) == "1 new message on GIF website!"
    assert status_text(NEW) == "2 new messages on GIF website!"
