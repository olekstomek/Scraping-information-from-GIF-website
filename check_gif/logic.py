"""GUI-independent rules of the application, kept separate so they can be unit tested."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from check_gif.register import CheckResult, NewDecision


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

    ``new_messages`` already counts only decisions the user has not been told
    about (see ``register.summarize``), so the dialog is shown exactly once for each
    new decision, during automatic and manual checks alike, and never repeats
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


def day_counter(new_decision: NewDecision, today: date, found_at: datetime | None = None) -> str:
    """E.g. "(2/3 today, found at 18:09)": the 2nd of 3 decisions published today,
    found by the check at 18:09."""
    day = new_decision.decision.issued
    if day == today:
        when = "today"
    elif day == today - timedelta(days=1):
        when = "yesterday"
    else:
        when = f"on {day.isoformat()}"
    found = f", found at {found_at:%H:%M}" if found_at is not None else ""
    return f"({new_decision.number}/{new_decision.of_day} {when}{found})"


def _shorten(text: str) -> str:
    if len(text) > MAX_TITLE_LENGTH:
        return text[: MAX_TITLE_LENGTH - 1].rstrip() + "…"
    return text


def notification_text(result: CheckResult, today: date | None = None) -> str:
    """Text of the "open the GIF page?" dialog: every new decision, newest first, as::

        • <products>
           <kinds of decision> · <decision number> · <marketing authorisation holder>
           (<counter for that day>, found at <time of the check>)

    A decision with several reasons (e.g. withdrawal and a ban on placing on the market of
    the same product) is one item. ``today`` defaults to the day the check judged by
    (``result.today``)."""
    today = today or result.today or date.today()
    lines = ["New decisions in the register of Główny Inspektorat Farmaceutyczny (GIF):", ""]
    for new_decision in result.new_decisions[:MAX_LISTED]:
        decision = new_decision.decision
        lines.append(f"• {_shorten(decision.title or '(no product name)')}")
        if decision.details:
            lines.append(f"   {_shorten(decision.details)}")
        lines += [f"   {day_counter(new_decision, today, result.checked_at)}", ""]
    hidden = result.new_messages - MAX_LISTED
    if hidden > 0:
        lines += [f"… and {hidden} more.", ""]
    lines.append("Open the GIF register page?")
    return "\n".join(lines)
