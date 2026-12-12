"""Downloading GIF's register of decisions (its XML export) and finding the decisions not reported yet.

The register page (https://rdg.ezdrowie.gov.pl/) offers the whole register, since 2019, as one XML file::

    <Decyzje>
      <Decyzja>
        <DataDecyzji>2026-12-10</DataDecyzji>
        <NumerDecyzji>71/WC/ZW/2026</NumerDecyzji>
        <NumerSprawy>NNJ.5453.80.2026.ES.3</NumerSprawy>
        <Przyczyna>                                    (one or more)
          <PrzyczynaNazwa>Wycofanie z obrotu</PrzyczynaNazwa>
          <Produkt>                                    (zero or more)
            <NazwaProduktuLeczniczego>Slow-Mag B6</NazwaProduktuLeczniczego>
            <Moc>535 mg + 5 mg</Moc>
            <Postac>Tabletki dojelitowe</Postac>
            <NazwaPodmiotuOdpowiedzialnego>ETHIFARM Sp. z o.o.</NazwaPodmiotuOdpowiedzialnego>
            <Opakowanie>...GTIN, Seria...</Opakowanie>  (optional)
          </Produkt>
        </Przyczyna>
        <LinkDoPobraniaDecyzji>https://rdg.ezdrowie.gov.pl/pobierz-decyzje/EF4BFBD7-...</LinkDoPobraniaDecyzji>
      </Decyzja>
      ...
    </Decyzje>

Things learned from the real file (735 decisions, December 2026) that the code relies on:

* ``NumerDecyzji`` is NOT unique: a decision with two reasons is sometimes published as two entries
  with the same number (e.g. 70/WC/ZW/2026), and old entries have numbers like "Decyzja". The id in
  ``LinkDoPobraniaDecyzji`` (a GUID) is unique, so it is the key of a decision.
* The file is mostly, but not strictly, in date order: entries are sometimes added later with an
  earlier date. "New" is therefore "a key not seen before", not "a date after the last one seen".

Keys already reported are never forgotten (see :func:`summarize`): a download that misses some
entries must not make them "new" again when they come back.
"""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime

import requests
from lxml import etree

from check_gif import __version__
from check_gif.i18n import tr

log = logging.getLogger(__name__)

DEFAULT_URL = "https://rdg.ezdrowie.gov.pl/Decision/DownloadPublicXml"
DEFAULT_PAGE_URL = "https://rdg.ezdrowie.gov.pl/"
# Let you point the app at a test server, e.g. tests/fake_gif_server.py.
URL = os.environ.get("CHECK_GIF_URL", DEFAULT_URL)
# The page opened in the browser when there is something new.
PAGE_URL = os.environ.get("CHECK_GIF_PAGE_URL", DEFAULT_PAGE_URL)

# (connect timeout, read timeout) in seconds. Without it requests may wait forever.
TIMEOUT = (5, 30)
# The real file is about 1 MB; anything far bigger is not the register and is not read into memory.
MAX_DOWNLOAD_BYTES = 20 * 1024 * 1024
USER_AGENT = f"RDG-Checker/{__version__} (+https://github.com/olekstomek/Scraping-information-from-GIF-website)"
DATE_FORMATS = ("%Y-%m-%d", "%d.%m.%Y", "%d-%m-%Y", "%Y.%m.%d")
# The GUID in LinkDoPobraniaDecyzji, e.g. .../pobierz-decyzje/EF4BFBD7-B5CD-45AD-871C-54B7291A83CA.
# Searched anywhere in the link, so a query string or another path layout does not change the key.
_LINK_ID = re.compile(
    r"(?<![0-9A-Fa-f])([0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12})(?![0-9A-Fa-f])"
)

# The file comes from the internet: no DTD loading, no entity expansion (XXE, "billion laughs"), no network.
# Documents with a DOCTYPE are rejected altogether (see parse_register), as defusedxml does.
_PARSER = etree.XMLParser(resolve_entities=False, load_dtd=False, no_network=True, huge_tree=False)

# The kinds of decision (``<PrzyczynaNazwa>``) found in the real file (December 2026), the same as the
# "Rodzaj decyzji" list on the register page. Shown as checkboxes in the settings; a kind not listed
# here (one GIF adds later) is always reported, see ``is_wanted``.
DECISION_KINDS = (
    "Wycofanie z obrotu",
    "Wstrzymanie w obrocie",
    "Zakaz wprowadzania",
    "Ponowne dopuszczenie do obrotu",
    "Wstrzymanie reklam",
)


def normalize_kind(kind: str) -> str:
    """Compare kinds of decision ignoring case and extra spaces ("Wycofanie  z Obrotu")."""
    return " ".join(kind.split()).casefold()


def is_wanted(decision: Decision, ignored_kinds: Iterable[str]) -> bool:
    """False only if every kind of the decision is switched off in the settings.

    A decision with several reasons (e.g. withdrawal and a ban on placing on the market) is
    wanted if any of its kinds is; one without a kind, or of a kind the settings do not list
    (``ignored_kinds`` names only what the user switched off, so e.g. a kind GIF adds later), too.
    """
    ignored = {normalize_kind(kind) for kind in ignored_kinds}
    return not ignored or not decision.kinds or any(normalize_kind(kind) not in ignored for kind in decision.kinds)


class RegisterError(Exception):
    """The register could not be downloaded or is not the XML file the app expects."""


@dataclass(frozen=True, slots=True)
class Product:
    name: str
    strength: str = ""  # Moc
    form: str = ""  # Postac
    holder: str = ""  # NazwaPodmiotuOdpowiedzialnego (marketing authorisation holder)

    @property
    def description(self) -> str:
        """E.g. "Slow-Mag B6 535 mg + 5 mg, Tabletki dojelitowe"."""
        name = " ".join(part for part in (self.name, self.strength) if part)
        return ", ".join(part for part in (name, self.form) if part)


@dataclass(frozen=True, slots=True)
class Reason:
    """One ``<Przyczyna>``: the kind of decision (e.g. "Wycofanie z obrotu") and the products it covers."""

    kind: str
    products: tuple[Product, ...] = ()


@dataclass(frozen=True, slots=True)
class Decision:
    key: str  # unique, see the module docstring
    issued: date
    number: str = ""
    reasons: tuple[Reason, ...] = ()
    link: str = ""

    @property
    def products(self) -> tuple[Product, ...]:
        """Every product once, in order: a decision with two reasons usually lists the same product twice."""
        return tuple(dict.fromkeys(p for reason in self.reasons for p in reason.products))

    @property
    def kinds(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(reason.kind for reason in self.reasons if reason.kind))

    @property
    def title(self) -> str:
        return "; ".join(dict.fromkeys(p.description for p in self.products if p.description))

    @property
    def details(self) -> str:
        """E.g. "Wycofanie z obrotu, Zakaz wprowadzania · 71/WC/ZW/2026 · ETHIFARM Sp. z o.o."."""
        holders = ", ".join(dict.fromkeys(p.holder for p in self.products if p.holder))
        return " · ".join(part for part in (", ".join(self.kinds), self.number, holders) if part)


@dataclass(frozen=True, slots=True)
class Seen:
    """The keys of the decisions the user has already been told about."""

    keys: frozenset[str]


@dataclass(frozen=True, slots=True)
class LastSeen:
    """The marker of versions before the XML source: the newest date reported and how many items it had.

    Only read from an old ``last_seen.json``, so the first check after the update does not report
    the whole register; the next saved marker is a :class:`Seen`.
    """

    latest_date: date
    count: int


@dataclass(frozen=True, slots=True)
class Validators:
    """HTTP cache validators of the last download, sent back so an unchanged file is not downloaded again."""

    etag: str | None = None
    last_modified: str | None = None

    def headers(self) -> dict[str, str]:
        headers = {}
        if self.etag:
            headers["If-None-Match"] = self.etag
        if self.last_modified:
            headers["If-Modified-Since"] = self.last_modified
        return headers


@dataclass(frozen=True, slots=True)
class Download:
    content: bytes | None  # None: not modified since ``validators`` (HTTP 304)
    validators: Validators


@dataclass(frozen=True, slots=True)
class NewDecision:
    """A decision not reported yet, with its place among the decisions of its day."""

    decision: Decision
    number: int  # 1 = published first that day (order of the file)
    of_day: int  # how many decisions that day has in the register


@dataclass(frozen=True, slots=True)
class CheckResult:
    # Newest first, as the window lists them.
    new_decisions: tuple[NewDecision, ...]
    # What the register holds now; becomes the stored marker once the result has been reported.
    seen: Seen | LastSeen | None
    # Local time when the register was downloaded, i.e. when these decisions were found.
    checked_at: datetime | None = None
    # The day the check judged "today" by (summarize's ``today``). The window says "today" /
    # "yesterday" relative to it, not to the clock when the window opens, which may be
    # after midnight.
    today: date | None = field(default=None, compare=False)
    # Send these with the next request (see Validators).
    validators: Validators | None = field(default=None, compare=False)
    # Every decision of the register, in the order of the file, for the list in the main window
    # (see recent_decisions; the app filters it again when the wanted kinds change). None when the
    # register was not downloaded (HTTP 304): the last list still holds.
    decisions: tuple[Decision, ...] | None = field(default=None, compare=False, repr=False)

    @property
    def new_messages(self) -> int:
        return len(self.new_decisions)


def fetch_register(
    url: str = URL,
    *,
    validators: Validators | None = None,
    session: requests.Session | None = None,
    timeout: float | tuple[float, float] = TIMEOUT,
) -> Download:
    """Download ``url``. TLS verification is always on.

    With ``validators`` from the previous download the request is conditional: if the server
    says the file has not changed (HTTP 304), ``content`` is None and nothing is downloaded.
    """
    http = session or requests.Session()
    headers = {"User-Agent": USER_AGENT} | (validators.headers() if validators else {})
    try:
        with http.get(url, timeout=timeout, headers=headers, stream=True) as response:
            if response.status_code == requests.codes.not_modified:
                if validators is None:
                    raise RegisterError(tr("register.not_modified", url=url))
                return Download(None, validators)
            response.raise_for_status()
            content = _read_limited(response, url)
            fresh = Validators(response.headers.get("ETag"), response.headers.get("Last-Modified"))
    except requests.RequestException as exc:
        raise RegisterError(tr("register.download_failed", url=url, error=exc)) from exc
    finally:
        if session is None:
            http.close()
    return Download(content, fresh)


def _read_limited(response: requests.Response, url: str) -> bytes:
    too_big = RegisterError(tr("register.too_big", url=url, limit=MAX_DOWNLOAD_BYTES))
    length = response.headers.get("Content-Length", "")
    if length.isdigit() and int(length) > MAX_DOWNLOAD_BYTES:
        raise too_big
    chunks = []
    size = 0
    for chunk in response.iter_content(chunk_size=64 * 1024):
        size += len(chunk)
        if size > MAX_DOWNLOAD_BYTES:
            raise too_big
        chunks.append(chunk)
    return b"".join(chunks)


def parse_date(text: str) -> date | None:
    # Accepts "2026-12-10" and, in case the export changes, "2026-12-10T00:00:00" or "10.12.2026 r.".
    candidate = re.split(r"[\sT]", text.strip(), maxsplit=1)[0].removesuffix("r.")
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(candidate, fmt).date()
        except ValueError:
            continue
    return None


def parse_register(content: bytes) -> list[Decision]:
    """Return every decision of the XML export, in the order of the file.

    Entries without a valid date are skipped (and logged). Raises RegisterError when the
    content is not the register, e.g. an HTML maintenance page served with status 200.
    """
    if not content or not content.strip():
        raise RegisterError(tr("register.empty"))
    try:
        root = etree.fromstring(content, _PARSER)
    except (etree.XMLSyntaxError, ValueError) as exc:
        raise RegisterError(tr("register.invalid_xml", error=exc)) from exc
    if root.getroottree().docinfo.doctype:
        # The real export has none; a DTD in a file from the internet is only good for entity tricks.
        raise RegisterError(tr("register.dtd"))
    if _local_name(root) != "Decyzje":
        raise RegisterError(tr("register.unexpected_root", root=_local_name(root)))

    decisions = []
    for element in _children(root, "Decyzja"):
        decision = _decision(element)
        if decision is not None:
            decisions.append(decision)
    if not decisions:
        raise RegisterError(tr("register.no_decisions"))
    return decisions


def _local_name(element: etree._Element) -> str:
    # Tolerates a default namespace being added to the export one day.
    return etree.QName(element).localname if isinstance(element.tag, str) else ""


def _children(element: etree._Element, name: str) -> list[etree._Element]:
    return [child for child in element if _local_name(child) == name]


def _text(element: etree._Element, name: str) -> str:
    for child in _children(element, name):
        return " ".join("".join(child.itertext()).split())
    return ""


def _decision(element: etree._Element) -> Decision | None:
    number = _text(element, "NumerDecyzji")
    raw_date = _text(element, "DataDecyzji")
    issued = parse_date(raw_date)
    if issued is None:
        log.warning("Skipping decision %r with an invalid date %r", number, raw_date)
        return None
    reasons = tuple(
        Reason(
            _text(reason, "PrzyczynaNazwa"),
            tuple(
                Product(
                    _text(product, "NazwaProduktuLeczniczego"),
                    _text(product, "Moc"),
                    _text(product, "Postac"),
                    _text(product, "NazwaPodmiotuOdpowiedzialnego"),
                )
                for product in _children(reason, "Produkt")
            ),
        )
        for reason in _children(element, "Przyczyna")
    )
    link = _text(element, "LinkDoPobraniaDecyzji")
    match = _LINK_ID.search(link)
    if match:
        key = match.group(1).upper()
    elif link:
        # A link without a GUID (never seen in the real file) still identifies the entry.
        key = link
    else:
        # No link (never seen in the real file): fall back on what identifies the entry best.
        key = "|".join(
            [issued.isoformat(), number, *(f"{r.kind}:{p.description}" for r in reasons for p in r.products)]
        )
    return Decision(key, issued, number, reasons, link)


def summarize(
    decisions: Iterable[Decision],
    today: date,
    seen: Seen | LastSeen | None = None,
    ignored_kinds: Iterable[str] = (),
) -> CheckResult:
    """Find the decisions the user has not been told about yet.

    * ``Seen`` (the usual case): every decision whose key is not in it is new, whatever its
      date, so decisions published while the computer was off, or added later with an
      earlier date, are not lost.
    * ``None`` (first run): only the decisions dated today are new; the rest of the register
      (years of decisions) is taken as already known.
    * ``LastSeen`` (marker of a version that read the HTML page): everything dated after its
      date is new, plus the decisions of that day beyond its count.

    The new marker holds the keys of ``seen`` plus those of the register now: keys are never
    dropped, so a download that misses some entries (a partial export) does not make them
    "new" again later. The register grows by about 100 decisions a year, i.e. ~4 KB of keys.

    If less than half of the register matches a non-empty ``seen``, the keys must have changed
    (e.g. a new link format), not the register: reporting all of it would flood the window
    with years of decisions, so it is treated like a first run (only today's decisions are new).

    Decisions of the kinds in ``ignored_kinds`` (switched off in the settings, see ``is_wanted``)
    are not reported, but their keys go into the marker like all others, so switching a kind
    back on later does not report years of old decisions of that kind.

    Each new decision gets its number within its day (1 = first in the file that day) and
    that day's total, e.g. 2 of 2. Both count only the wanted decisions, so with a kind
    switched off the counter does not speak of decisions the user never sees.
    """
    ignored_kinds = tuple(ignored_kinds)
    decisions = list(decisions)
    current = frozenset(d.key for d in decisions)
    known = seen.keys if isinstance(seen, Seen) else frozenset()
    if known and 2 * len(current & known) < len(current):
        log.warning(
            "Only %d of %d decisions in the register match the %d stored keys - did the export format "
            "change? Reporting only the decisions dated today.",
            len(current & known),
            len(current),
            len(known),
        )
        seen = None
    per_day: dict[date, list[Decision]] = {}
    for decision in decisions:
        per_day.setdefault(decision.issued, []).append(decision)

    new = []
    # A key listed twice (never seen in the real file) is one decision, reported once.
    reported: set[str] = set()
    for day, of_day in per_day.items():
        wanted = [is_wanted(decision, ignored_kinds) for decision in of_day]
        number = 0
        # ``position`` counts all entries of the day, as a LastSeen marker did; ``number`` only
        # the wanted ones.
        for position, (decision, is_reported) in enumerate(zip(of_day, wanted, strict=True), start=1):
            if not is_reported:
                continue
            number += 1
            if isinstance(seen, Seen):
                is_new = decision.key not in seen.keys
            elif isinstance(seen, LastSeen):
                is_new = day > seen.latest_date or (day == seen.latest_date and position > seen.count)
            else:
                is_new = day == today
            if is_new and decision.key not in reported:
                reported.add(decision.key)
                new.append(NewDecision(decision, number, sum(wanted)))
    new.sort(key=lambda n: (n.decision.issued, n.number), reverse=True)
    return CheckResult(
        new_decisions=tuple(new),
        seen=Seen(known | current),
        today=today,
        decisions=tuple(decisions),
    )


# How many decisions the main window lists (about two months of the register).
RECENT_LIMIT = 30


def recent_decisions(
    decisions: Iterable[Decision], ignored_kinds: Iterable[str] = (), limit: int = RECENT_LIMIT
) -> tuple[Decision, ...]:
    """The ``limit`` newest decisions of the kinds the user wants, newest first.

    By date; on the same day the one later in the file (published later) comes first, as in
    the "new decisions" window. A key listed twice (never seen in the real file) is listed once,
    the later entry: the main window's list uses the keys as row ids, which must be unique."""
    ignored_kinds = tuple(ignored_kinds)
    wanted = [(d.issued, index, d) for index, d in enumerate(decisions) if is_wanted(d, ignored_kinds)]
    wanted.sort(key=lambda item: (item[0], item[1]), reverse=True)
    unique: dict[str, Decision] = {}
    for _, _, d in wanted:
        unique.setdefault(d.key, d)
        if len(unique) == limit:
            break
    return tuple(unique.values())


def check_for_new_messages(
    today: date,
    url: str = URL,
    seen: Seen | LastSeen | None = None,
    *,
    validators: Validators | None = None,
    session: requests.Session | None = None,
    timeout: float | tuple[float, float] = TIMEOUT,
    ignored_kinds: Iterable[str] = (),
) -> CheckResult:
    # Validators only make sense together with the marker of the same download.
    download = fetch_register(
        url, validators=validators if seen is not None else None, session=session, timeout=timeout
    )
    checked_at = datetime.now()
    if download.content is None:
        return CheckResult((), seen, checked_at=checked_at, today=today, validators=download.validators)
    result = summarize(parse_register(download.content), today, seen, ignored_kinds)
    return CheckResult(
        result.new_decisions,
        result.seen,
        checked_at=checked_at,
        today=today,
        validators=download.validators,
        decisions=result.decisions,
    )
