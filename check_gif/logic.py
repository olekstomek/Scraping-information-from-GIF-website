"""GUI-independent rules of the application, kept separate so they can be unit tested."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from urllib.parse import urlsplit

from check_gif.register import DECISION_KINDS, CheckResult, Decision, NewDecision, normalize_kind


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


def filter_warning(ignored_kinds: tuple[str, ...]) -> str:
    """Warning under the main window while some kinds of decision are switched off, "" otherwise."""
    ignored = {normalize_kind(kind) for kind in ignored_kinds}
    if not ignored:
        return ""
    wanted = [kind for kind in DECISION_KINDS if normalize_kind(kind) not in ignored]
    return (
        "⚠ Filtered: not all decisions are reported, only these kinds chosen in the settings: "
        f"{', '.join(wanted) or '(none of the known kinds)'} (and kinds GIF may add in the future)."
    )


def should_notify(result: CheckResult) -> bool:
    """Decide whether to show the "new decisions" window.

    ``new_messages`` already counts only decisions the user has not been told
    about (see ``register.summarize``), so the window shows each new decision
    exactly once, during automatic and manual checks alike, and never repeats
    every few minutes for the same ones.
    """
    return result.new_messages > 0


def status_text(result: CheckResult) -> str:
    if result.new_messages == 0:
        return "No new messages"
    if result.new_messages == 1:
        return "1 new message on GIF website!"
    return f"{result.new_messages} new messages on GIF website!"


# The window scrolls, so every new decision gets its "Download decision" button; the cap only
# keeps the window responsive if something unexpected (e.g. a reshuffled register) floods it.
MAX_LISTED = 200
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


def entry_text(new_decision: NewDecision, today: date, found_at: datetime | None = None) -> str:
    """One decision in the "new decisions" window::

        • <products>
           <kinds of decision> · <decision number> · <marketing authorisation holder>
           (<counter for that day>, found at <time of the check>)

    A decision with several reasons (e.g. withdrawal and a ban on placing on the market of
    the same product) is one item."""
    decision = new_decision.decision
    lines = [f"• {_shorten(decision.title or '(no product name)')}"]
    if decision.details:
        lines.append(f"   {_shorten(decision.details)}")
    lines.append(f"   {day_counter(new_decision, today, found_at)}")
    return "\n".join(lines)


# Decisions are downloaded from the register's own site only: the link comes from a file on the
# internet, so anything else (another host, http:, file:, javascript:...) is never opened.
DOWNLOAD_HOST = "rdg.ezdrowie.gov.pl"


def download_url(decision: Decision) -> str | None:
    """The decision's ``LinkDoPobraniaDecyzji`` if it is safe to open in the browser, else None."""
    link = decision.link.strip()
    if not link or any(ch.isspace() or not ch.isprintable() for ch in link):
        return None
    try:
        parts = urlsplit(link)
        port = parts.port
    except ValueError:
        return None
    if parts.scheme.lower() != "https" or parts.hostname != DOWNLOAD_HOST:
        return None
    if parts.username is not None or parts.password is not None or port not in (None, 443):
        return None
    return link
