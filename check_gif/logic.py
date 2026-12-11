"""GUI-independent rules of the application, kept separate so they can be unit tested."""

from __future__ import annotations

from check_gif.scraper import CheckResult


class Countdown:
    """Seconds left to the next automatic check.

    Changing ``interval`` does not touch the running countdown: as described in
    the README, the new value is used after the next check.
    """

    def __init__(self, interval: int) -> None:
        self.interval = interval
        self.remaining = interval

    def tick(self) -> bool:
        """Advance by one second. Returns True when a check is due (and restarts)."""
        self.remaining -= 1
        if self.remaining <= 0:
            self.remaining = self.interval
            return True
        return False

    def reset(self) -> None:
        self.remaining = self.interval


def should_notify(result: CheckResult) -> bool:
    """Decide whether to show the "open the GIF page?" dialog.

    ``new_messages`` already counts only announcements the user has not been told
    about (see ``scraper.summarize``), so the dialog is shown exactly once for each
    new announcement, during automatic and manual checks alike, and never repeats
    every few minutes for the same ones.
    """
    return result.new_messages > 0


def status_text(result: CheckResult) -> str:
    if result.new_messages == 0:
        return "No new messages"
    if result.new_messages == 1:
        return "1 new message on GIF website!"
    return f"{result.new_messages} new messages on GIF website!"
