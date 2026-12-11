"""GUI-independent rules of the application, kept separate so they can be unit tested."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from check_gif.scraper import CheckResult, NewEntry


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


# The dialog must fit on the screen even after a long weekend.
MAX_LISTED = 10
MAX_TITLE_LENGTH = 200


def day_counter(new_entry: NewEntry, today: date, found_at: datetime | None = None) -> str:
    """E.g. "(2/3 today, found at 18:09)": the 2nd of 3 announcements published today,
    found by the check at 18:09."""
    day = new_entry.entry.published
    if day == today:
        when = "today"
    elif day == today - timedelta(days=1):
        when = "yesterday"
    else:
        when = f"on {day.isoformat()}"
    found = f", found at {found_at:%H:%M}" if found_at is not None else ""
    return f"({new_entry.number}/{new_entry.of_day} {when}{found})"


def notification_text(result: CheckResult, today: date | None = None) -> str:
    """Text of the "open the GIF page?" dialog: the title of every new announcement, newest
    first, with its counter for that day and the time of the check that found it underneath.

    ``today`` defaults to the day the check judged by (``result.today``)."""
    today = today or result.today or date.today()
    lines = ["New information on the website of Główny Inspektorat Farmaceutyczny (GIF):", ""]
    for new_entry in result.new_entries[:MAX_LISTED]:
        title = new_entry.entry.title or "(no title)"
        if len(title) > MAX_TITLE_LENGTH:
            title = title[: MAX_TITLE_LENGTH - 1].rstrip() + "…"
        lines += [f"• {title}", f"   {day_counter(new_entry, today, result.checked_at)}", ""]
    hidden = result.new_messages - MAX_LISTED
    if hidden > 0:
        lines += [f"… and {hidden} more.", ""]
    lines.append("Open the GIF page with messages?")
    return "\n".join(lines)
