from datetime import date

import pytest

from check_gif import scraper
from check_gif.scraper import CheckResult, Entry, LastSeen, NewEntry, ScrapeError
from tests.conftest import TODAY
from tests.fake_gif_server import FIXTURES, render


def fixture_html(name: str, today: date = TODAY) -> str:
    return render((FIXTURES / name).read_text(encoding="utf-8"), today)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2026-12-10", date(2026, 12, 10)),
        ("  2026-12-10\n", date(2026, 12, 10)),
        ("10.12.2026", date(2026, 12, 10)),
        ("10.12.2026 14:03", date(2026, 12, 10)),
        ("10-12-2026", date(2026, 12, 10)),
        ("2026.12.10", date(2026, 12, 10)),
        ("2026-12-10T14:03", date(2026, 12, 10)),
        ("2026-12-10T14:03:00+01:00", date(2026, 12, 10)),
        ("10.12.2026 r.", date(2026, 12, 10)),
        ("10.12.2026r.", date(2026, 12, 10)),
        ("T", None),
        ("", None),
        ("wczoraj", None),
        ("2026-13-45", None),
    ],
)
def test_parse_date(text: str, expected: date | None) -> None:
    assert scraper.parse_date(text) == expected


class TestExtractPublicationDates:
    def test_reads_date_column_and_skips_header(self) -> None:
        dates = scraper.extract_publication_dates(fixture_html("gif_decisions.html"))

        assert dates == [TODAY, TODAY, date(2026, 12, 9), date(2026, 11, 30)]

    def test_works_without_tbody_and_with_dotted_dates(self) -> None:
        # The original XPath //table/tbody/tr/... returned nothing for such a page.
        dates = scraper.extract_publication_dates(fixture_html("no_tbody_dotted_dates.html"))

        assert dates == [date(2026, 12, 10), date(2026, 12, 9)]

    def test_accepts_bytes(self) -> None:
        content = fixture_html("gif_decisions.html").encode("utf-8")

        assert len(scraper.extract_publication_dates(content)) == 4

    @pytest.mark.parametrize(
        ("name", "message"),
        [("no_table.html", "No table"), ("layout_changed.html", "does not contain any dates")],
    )
    def test_unexpected_layout_raises(self, name: str, message: str) -> None:
        with pytest.raises(ScrapeError, match=message):
            scraper.extract_publication_dates(fixture_html(name))

    def test_empty_page_raises(self) -> None:
        with pytest.raises(ScrapeError, match="empty"):
            scraper.extract_publication_dates(b"")

    @pytest.mark.parametrize(
        "content",
        [b"   \n", b"<!-- maintenance -->", '<?xml version="1.0" encoding="utf-8"?><html></html>'],
    )
    def test_unparsable_page_raises_scrape_error(self, content: bytes | str) -> None:
        # lxml raises ParserError / ValueError here; the GUI only handles ScrapeError.
        with pytest.raises(ScrapeError, match="cannot be parsed"):
            scraper.extract_publication_dates(content)


YESTERDAY = date(2026, 12, 9)


class TestSummarize:
    def test_first_run_counts_messages_from_today(self) -> None:
        result = scraper.summarize([TODAY, TODAY, YESTERDAY], TODAY)

        assert (result.new_messages, result.newest) == (2, LastSeen(TODAY, 2))

    def test_first_run_without_messages_today(self) -> None:
        result = scraper.summarize([YESTERDAY, date(2026, 11, 30)], TODAY)

        assert (result.new_messages, result.newest) == (0, LastSeen(YESTERDAY, 1))

    def test_already_seen_messages_are_not_new(self) -> None:
        result = scraper.summarize([TODAY, TODAY, YESTERDAY], TODAY, LastSeen(TODAY, 2))

        assert result.new_messages == 0

    def test_message_added_later_the_same_day_is_new(self) -> None:
        # Two were reported at 9:00, a third one appeared at 14:00.
        result = scraper.summarize([TODAY, TODAY, TODAY, YESTERDAY], TODAY, LastSeen(TODAY, 2))

        assert (result.new_messages, result.newest) == (1, LastSeen(TODAY, 3))

    def test_messages_published_while_the_computer_was_off_are_new(self) -> None:
        # Last seen on Friday; on Monday the Friday-evening and weekend announcements count too.
        friday, saturday, monday = date(2026, 12, 4), date(2026, 12, 5), date(2026, 12, 7)
        page = [monday, saturday, friday, friday, date(2026, 12, 3)]

        result = scraper.summarize(page, monday, LastSeen(friday, 1))

        assert (result.new_messages, result.newest) == (3, LastSeen(monday, 1))

    def test_removed_message_does_not_hide_a_new_one(self) -> None:
        # Of the 2 seen on the 10th one was removed, so the page shows 1; then one is added.
        assert scraper.summarize([TODAY, YESTERDAY], TODAY, LastSeen(TODAY, 2)).new_messages == 0
        assert scraper.summarize([TODAY, TODAY, YESTERDAY], TODAY, LastSeen(TODAY, 1)).new_messages == 1

    def test_future_dates_are_ignored_until_their_day(self) -> None:
        typo = date(2027, 1, 10)

        result = scraper.summarize([typo, TODAY, YESTERDAY], TODAY, LastSeen(YESTERDAY, 1))

        assert (result.new_messages, result.newest) == (1, LastSeen(TODAY, 1))
        assert scraper.summarize([typo], typo, LastSeen(TODAY, 1)).new_messages == 1

    def test_only_future_dates_keep_the_previous_marker(self) -> None:
        seen = LastSeen(YESTERDAY, 1)

        assert scraper.summarize([date(2027, 1, 1)], TODAY, seen) == CheckResult((), seen)


class TestEntries:
    def test_titles_come_from_the_named_column(self) -> None:
        entries = scraper.extract_entries(fixture_html("gif_decisions.html"))

        assert entries[:2] == [
            Entry(TODAY, "Paracetamolum Testowe 500 mg, tabletki"),
            Entry(TODAY, "Ibuprofenum Testowe 200 mg, kapsułki"),
        ]

    def test_title_column_found_by_header_and_whitespace_normalised(self) -> None:
        page = """<table>
            <tr><th>Data publikacji</th><th>Lp.</th><th>Tytuł komunikatu</th></tr>
            <tr><td>2026-12-10</td><td>1</td><td>  Komunikat
                 w sprawie <b>X</b> </td></tr>
        </table>"""

        assert scraper.extract_entries(page, column=1) == [Entry(TODAY, "Komunikat w sprawie X")]

    def test_without_header_the_default_title_column_is_used(self) -> None:
        page = "<table><tr><td>1</td><td>Produkt A</td><td>2026-12-10</td></tr></table>"

        assert scraper.extract_entries(page) == [Entry(TODAY, "Produkt A")]

    def test_row_too_short_for_a_title_gets_an_empty_one(self) -> None:
        page = "<table><tr><td>2026-12-10</td></tr></table>"

        assert scraper.extract_entries(page, column=1) == [Entry(TODAY, "")]


class TestNumberingWithinTheDay:
    PAGE_NEWEST_FIRST = [Entry(TODAY, "C"), Entry(TODAY, "B"), Entry(TODAY, "A"), Entry(YESTERDAY, "Z")]

    def test_newest_first_page(self) -> None:
        result = scraper.summarize(self.PAGE_NEWEST_FIRST, TODAY)

        assert result.new_entries == (
            NewEntry(Entry(TODAY, "C"), 3, 3),
            NewEntry(Entry(TODAY, "B"), 2, 3),
            NewEntry(Entry(TODAY, "A"), 1, 3),
        )

    def test_oldest_first_page_gives_the_same_result(self) -> None:
        oldest_first = self.PAGE_NEWEST_FIRST[::-1]

        assert scraper.summarize(oldest_first, TODAY) == scraper.summarize(self.PAGE_NEWEST_FIRST, TODAY)

    def test_only_the_added_one_is_listed_with_its_number(self) -> None:
        # A and B were reported in the morning; C came later and is the 3rd of 3 today.
        result = scraper.summarize(self.PAGE_NEWEST_FIRST, TODAY, LastSeen(TODAY, 2))

        assert result.new_entries == (NewEntry(Entry(TODAY, "C"), 3, 3),)

    def test_older_days_are_numbered_within_their_own_day(self) -> None:
        result = scraper.summarize(self.PAGE_NEWEST_FIRST, TODAY, LastSeen(date(2026, 12, 1), 1))

        assert [(n.entry.title, n.number, n.of_day) for n in result.new_entries] == [
            ("C", 3, 3),
            ("B", 2, 3),
            ("A", 1, 3),
            ("Z", 1, 1),
        ]


class TestAgainstFakeGifServer:
    """End-to-end over real HTTP, but only to the local fake server."""

    def test_new_messages_today(self, fake_gif) -> None:
        result = scraper.check_for_new_messages(TODAY, fake_gif.url("gif_decisions.html"))

        assert (result.new_messages, result.newest) == (2, LastSeen(TODAY, 2))
        assert [(n.entry.title, n.number, n.of_day) for n in result.new_entries] == [
            ("Paracetamolum Testowe 500 mg, tabletki", 2, 2),
            ("Ibuprofenum Testowe 200 mg, kapsułki", 1, 2),
        ]

    def test_records_when_the_page_was_checked(self, fake_gif) -> None:
        from datetime import datetime

        before = datetime.now()
        result = scraper.check_for_new_messages(TODAY, fake_gif.url("gif_decisions.html"))

        assert before <= result.checked_at <= datetime.now()

    def test_no_new_messages_next_day_when_already_seen(self, fake_gif) -> None:
        tomorrow = date(2026, 12, 11)

        result = scraper.check_for_new_messages(tomorrow, fake_gif.url("gif_decisions.html"), LastSeen(TODAY, 2))

        assert (result.new_messages, result.newest) == (0, LastSeen(TODAY, 2))

    def test_sends_user_agent(self, fake_gif, monkeypatch) -> None:
        import requests

        seen = {}
        real_get = requests.Session.get

        def spy(self, url, **kwargs):
            seen.update(kwargs)
            return real_get(self, url, **kwargs)

        monkeypatch.setattr(requests.Session, "get", spy)
        scraper.fetch_page(fake_gif.url("gif_decisions.html"))

        assert seen["headers"]["User-Agent"].startswith("Check_GIF")
        assert seen["timeout"] == scraper.TIMEOUT

    @pytest.mark.parametrize("status", [404, 500, 503])
    def test_http_error_raises_scrape_error(self, fake_gif, status: int) -> None:
        with pytest.raises(ScrapeError, match=str(status)):
            scraper.check_for_new_messages(TODAY, fake_gif.url(f"status/{status}"))

    def test_missing_page_raises(self, fake_gif) -> None:
        with pytest.raises(ScrapeError, match="404"):
            scraper.check_for_new_messages(TODAY, fake_gif.url("archiwum-decyzje.html"))

    def test_timeout_raises_scrape_error(self, fake_gif) -> None:
        with pytest.raises(ScrapeError, match="Cannot download"):
            scraper.fetch_page(fake_gif.url("slow"), timeout=0.2)

    def test_connection_refused_raises_scrape_error(self) -> None:
        import socket

        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            free_port = s.getsockname()[1]

        with pytest.raises(ScrapeError):
            scraper.fetch_page(f"http://127.0.0.1:{free_port}/", timeout=1)

    def test_layout_change_is_reported(self, fake_gif) -> None:
        with pytest.raises(ScrapeError, match="layout"):
            scraper.check_for_new_messages(TODAY, fake_gif.url("layout_changed.html"))


def test_url_can_be_overridden_by_env(monkeypatch) -> None:
    import importlib

    monkeypatch.setenv("CHECK_GIF_URL", "http://127.0.0.1:9/test.html")
    try:
        assert importlib.reload(scraper).URL == "http://127.0.0.1:9/test.html"
    finally:
        monkeypatch.delenv("CHECK_GIF_URL")
        importlib.reload(scraper)
    assert scraper.URL == scraper.DEFAULT_URL
