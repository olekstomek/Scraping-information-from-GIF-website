"""Downloading the GIF page and extracting publication dates from its table.

GIF does not offer an API, so the application reads an HTML table in which
one column contains the publication date of each announcement.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import date, datetime

import requests
from lxml import etree, html

DEFAULT_URL = "https://rdg.rejestrymedyczne.csioz.gov.pl/"
# Lets you point the app at a test page, e.g. tests/fake_gif_server.py.
URL = os.environ.get("CHECK_GIF_URL", DEFAULT_URL)

# 1-based index of the table column holding the publication date.
DATE_COLUMN = 3
# 1-based index of the column with the announcement's title, used when no header names it.
TITLE_COLUMN = 2
# Header words that mark the title column (compared in lower case).
TITLE_HEADER_WORDS = ("tytuł", "nazwa", "produkt", "temat", "title")
# (connect timeout, read timeout) in seconds. Without it requests may wait forever.
TIMEOUT = (5, 30)
USER_AGENT = "Check_GIF (+https://github.com/olekstomek/Scraping-information-from-GIF-website)"
DATE_FORMATS = ("%Y-%m-%d", "%d.%m.%Y", "%d-%m-%Y", "%Y.%m.%d")


class ScrapeError(Exception):
    """The page could not be downloaded or does not contain the expected table."""


@dataclass(frozen=True, slots=True)
class LastSeen:
    """The newest announcement already reported: its date and how many rows had that date."""

    latest_date: date
    count: int


@dataclass(frozen=True, slots=True)
class Entry:
    """One row of the GIF table."""

    published: date
    title: str


@dataclass(frozen=True, slots=True)
class NewEntry:
    """An announcement not reported yet, with its place among the announcements of its day."""

    entry: Entry
    number: int  # 1 = published first that day
    of_day: int  # how many announcements that day has on the page


@dataclass(frozen=True, slots=True)
class CheckResult:
    # Newest first, as the dialog lists them.
    new_entries: tuple[NewEntry, ...]
    # What the page shows now; becomes the new LastSeen once the result has been reported.
    # None only when the page has no announcement dated today or earlier.
    newest: LastSeen | None
    # Local time when the page was downloaded, i.e. when these announcements were found.
    checked_at: datetime | None = None
    # The day the check judged "today" by (summarize's ``today``). The dialog says "today" /
    # "yesterday" relative to it, not to the clock when the dialog opens, which may be
    # after midnight.
    today: date | None = field(default=None, compare=False)

    @property
    def new_messages(self) -> int:
        return len(self.new_entries)


def fetch_page(
    url: str = URL,
    *,
    session: requests.Session | None = None,
    timeout: float | tuple[float, float] = TIMEOUT,
) -> bytes:
    """Download ``url`` and return the raw body. TLS verification is always on."""
    http = session or requests.Session()
    try:
        response = http.get(url, timeout=timeout, headers={"User-Agent": USER_AGENT})
        response.raise_for_status()
    except requests.RequestException as exc:
        raise ScrapeError(f"Cannot download {url}: {exc}") from exc
    finally:
        if session is None:
            http.close()
    return response.content


def parse_date(text: str) -> date | None:
    # Cells sometimes contain a time as well, e.g. "2026-12-10 14:03" or ISO "2026-12-10T14:03",
    # and Polish pages like to append "r." (rok), e.g. "10.12.2026 r." or "10.12.2026r.".
    candidate = re.split(r"[\sT]", text.strip(), maxsplit=1)[0].removesuffix("r.")
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(candidate, fmt).date()
        except ValueError:
            continue
    return None


def extract_entries(content: bytes | str, column: int = DATE_COLUMN) -> list[Entry]:
    """Return the date (from ``column``) and title of every data row of the first table, in page order.

    Header rows (``<th>`` only) and rows without a parsable date are skipped.
    ``//table//tr`` matches with and without ``<tbody>``; the original
    ``//table/tbody/tr`` silently found nothing when the page had no tbody.
    The title column is found by its header (see TITLE_HEADER_WORDS), otherwise TITLE_COLUMN.
    """
    if not content:
        raise ScrapeError("The page is empty")
    try:
        tree = html.fromstring(content)
    except (etree.ParserError, ValueError) as exc:
        # e.g. a whitespace-only maintenance page; lxml errors must not leak to the GUI.
        raise ScrapeError(f"The page cannot be parsed: {exc}") from exc
    tables = tree.xpath("//table")
    if not tables:
        raise ScrapeError("No table found on the page")
    title_column = _find_title_column(tables[0], date_column=column)

    entries = []
    for row in tables[0].xpath(".//tr[td]"):
        cells = row.xpath("./td")
        if len(cells) < column:
            continue
        parsed = parse_date(cells[column - 1].text_content())
        if parsed is None:
            continue
        title = _clean(cells[title_column - 1].text_content()) if len(cells) >= title_column else ""
        entries.append(Entry(parsed, title))

    if not entries:
        raise ScrapeError("The table does not contain any dates - did the page layout change?")
    return entries


def extract_publication_dates(content: bytes | str, column: int = DATE_COLUMN) -> list[date]:
    """Only the dates of :func:`extract_entries`."""
    return [entry.published for entry in extract_entries(content, column)]


def _clean(text: str) -> str:
    return " ".join(text.split())


def _find_title_column(table: html.HtmlElement, date_column: int) -> int:
    for header_row in table.xpath(".//tr[th]")[:1]:
        for index, cell in enumerate(header_row.xpath("./th|./td"), start=1):
            text = cell.text_content().lower()
            if index != date_column and any(word in text for word in TITLE_HEADER_WORDS):
                return index
    return TITLE_COLUMN


def _newest_first(entries: list[Entry]) -> list[Entry]:
    """The page order turned into newest-first order.

    The order is read from the dates themselves: if the last row is newer than the
    first one, the page lists the oldest first and is reversed. When all rows have the
    same date, newest-first is assumed (the usual order of registers like GIF's).
    """
    if len(entries) > 1 and entries[-1].published > entries[0].published:
        return entries[::-1]
    return entries


def summarize(entries: Iterable[Entry | date], today: date, seen: LastSeen | None = None) -> CheckResult:
    """Find the announcements the user has not been told about yet.

    * ``seen`` is None (first run): announcements dated today are new, as before.
    * otherwise: everything dated after ``seen.latest_date`` is new, plus rows
      added later to that same day (more rows with that date than ``seen.count``).
      So announcements published while the computer was off are not lost, and a
      third announcement at 14:00 is reported even if two were reported at 9:00.

    Each new announcement gets its number within its day (1 = published first that
    day, judged by the order of the rows) and that day's total, e.g. 3 of 3.

    Rows dated in the future (a typo on the page) are ignored until their day comes,
    otherwise they would hide every real announcement published before that date.
    ``entries`` may also be bare dates (no titles), e.g. in tests.
    """
    rows = [e if isinstance(e, Entry) else Entry(e, "") for e in entries]
    published = _newest_first([e for e in rows if e.published <= today])
    if not published:
        return CheckResult(new_entries=(), newest=seen, today=today)

    per_day: dict[date, int] = {}
    for entry in published:
        per_day[entry.published] = per_day.get(entry.published, 0) + 1
    latest = max(per_day)
    newest = LastSeen(latest, per_day[latest])

    new_entries = []
    position: dict[date, int] = {}
    for entry in published:  # newest first, so the first row of a day is its last announcement
        day = entry.published
        number = per_day[day] - position.get(day, 0)
        position[day] = position.get(day, 0) + 1
        if seen is None:
            is_new = day == today
        else:
            is_new = day > seen.latest_date or (day == seen.latest_date and number > seen.count)
        if is_new:
            new_entries.append(NewEntry(entry, number, per_day[day]))
    return CheckResult(new_entries=tuple(new_entries), newest=newest, today=today)


def check_for_new_messages(
    today: date,
    url: str = URL,
    seen: LastSeen | None = None,
    *,
    session: requests.Session | None = None,
    timeout: float | tuple[float, float] = TIMEOUT,
) -> CheckResult:
    content = fetch_page(url, session=session, timeout=timeout)
    checked_at = datetime.now()
    return replace(summarize(extract_entries(content), today, seen), checked_at=checked_at)
