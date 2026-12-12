"""GUI-independent rules of the application, kept separate so they can be unit tested."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from urllib.parse import urlsplit

from check_gif.i18n import tr, tr_plural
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
    return tr("filter.warning", kinds=", ".join(wanted) or tr("filter.no_known_kinds"))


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
        return tr("status.none")
    return tr_plural("status.new", result.new_messages)


# The window scrolls, so every new decision gets its "Download decision" button; the cap only
# keeps the window responsive if something unexpected (e.g. a reshuffled register) floods it.
MAX_LISTED = 200
MAX_TITLE_LENGTH = 200


def day_counter(new_decision: NewDecision, today: date, found_at: datetime | None = None) -> str:
    """E.g. "(2/3 today, found at 18:09)" ("(2/3 dzisiaj, znaleziono o 18:09)"): the 2nd of
    3 decisions published today, found by the check at 18:09."""
    day = new_decision.decision.issued
    if day == today:
        when = tr("counter.today")
    elif day == today - timedelta(days=1):
        when = tr("counter.yesterday")
    else:
        when = tr("counter.on_day", day=day.isoformat())
    found = tr("counter.found_at", time=f"{found_at:%H:%M}") if found_at is not None else ""
    return tr("counter", number=new_decision.number, of_day=new_decision.of_day, when=when, found=found)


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
    lines = [f"• {_shorten(decision.title or tr('decisions.no_product_name'))}"]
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


# How many decisions a desktop notification names; the rest are counted ("… and 2 more").
TOAST_LISTED = 3


def toast_text(result: CheckResult) -> tuple[str, str]:
    """Title and text of the desktop notification about ``result.new_decisions``::

    3 nowe decyzje GIF
    • Slow-Mag B6 535 mg + 5 mg, Tabletki dojelitowe (Wycofanie z obrotu, Zakaz wprowadzania)
    • ...
    """
    new = result.new_decisions
    title = tr_plural("toast.title", len(new))
    lines = []
    for new_decision in new[:TOAST_LISTED]:
        decision = new_decision.decision
        name = _shorten(decision.title or tr("decisions.no_product_name"))
        kinds = ", ".join(decision.kinds)
        lines.append(f"• {name} ({kinds})" if kinds else f"• {name}")
    if len(new) > TOAST_LISTED:
        lines.append(tr("toast.more", count=len(new) - TOAST_LISTED))
    return title, "\n".join(lines)
