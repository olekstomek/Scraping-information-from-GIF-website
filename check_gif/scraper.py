"""Downloading the GIF page and extracting publication dates from its table.

GIF does not offer an API, so the application reads an HTML table in which
one column contains the publication date of each announcement.
"""

from __future__ import annotations

import os
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime

import requests
from lxml import etree, html

DEFAULT_URL = "https://rdg.rejestrymedyczne.csioz.gov.pl/"
# Lets you point the app at a test page, e.g. tests/fake_gif_server.py.
URL = os.environ.get("CHECK_GIF_URL", DEFAULT_URL)

# 1-based index of the table column holding the publication date.
DATE_COLUMN = 3
# (connect timeout, read timeout) in seconds. Without it requests may wait forever.
TIMEOUT = (5, 30)
USER_AGENT = "Check_GIF (+https://github.com/olekstomek/Scraping-information-from-GIF-website)"
DATE_FORMATS = ("%Y-%m-%d", "%d.%m.%Y", "%d-%m-%Y", "%Y.%m.%d")


class ScrapeError(Exception):
    """The page could not be downloaded or does not contain the expected table."""


@dataclass(frozen=True, slots=True)
class CheckResult:
    new_messages: int
    latest_date: date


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
    text = text.strip()
    # Cells sometimes contain a time as well, e.g. "2026-12-10 14:03".
    candidate = text.split()[0] if text else ""
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(candidate, fmt).date()
        except ValueError:
            continue
    return None


def extract_publication_dates(content: bytes | str, column: int = DATE_COLUMN) -> list[date]:
    """Return the dates from ``column`` of every data row of the first table.

    Header rows (``<th>`` only) and rows without a parsable date are skipped.
    ``//table//tr`` matches with and without ``<tbody>``; the original
    ``//table/tbody/tr`` silently found nothing when the page had no tbody.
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

    dates = []
    for row in tables[0].xpath(".//tr[td]"):
        cells = row.xpath("./td")
        if len(cells) < column:
            continue
        parsed = parse_date(cells[column - 1].text_content())
        if parsed is not None:
            dates.append(parsed)

    if not dates:
        raise ScrapeError("The table does not contain any dates - did the page layout change?")
    return dates


def summarize(dates: Iterable[date], today: date) -> CheckResult:
    dates = list(dates)
    return CheckResult(new_messages=sum(d == today for d in dates), latest_date=max(dates))


def check_for_new_messages(
    today: date,
    url: str = URL,
    *,
    session: requests.Session | None = None,
    timeout: float | tuple[float, float] = TIMEOUT,
) -> CheckResult:
    content = fetch_page(url, session=session, timeout=timeout)
    return summarize(extract_publication_dates(content), today)
