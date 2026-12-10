from datetime import date

import pytest

from check_gif import scraper
from check_gif.scraper import CheckResult, ScrapeError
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


def test_summarize_counts_messages_from_today() -> None:
    result = scraper.summarize([TODAY, TODAY, date(2026, 12, 9)], TODAY)

    assert result == CheckResult(new_messages=2, latest_date=TODAY)


def test_summarize_without_messages_today() -> None:
    result = scraper.summarize([date(2026, 12, 9), date(2026, 11, 30)], TODAY)

    assert result == CheckResult(new_messages=0, latest_date=date(2026, 12, 9))


class TestAgainstFakeGifServer:
    """End-to-end over real HTTP, but only to the local fake server."""

    def test_new_messages_today(self, fake_gif) -> None:
        result = scraper.check_for_new_messages(TODAY, fake_gif.url("gif_decisions.html"))

        assert result == CheckResult(new_messages=2, latest_date=TODAY)

    def test_no_new_messages_next_day(self, fake_gif) -> None:
        tomorrow = date(2026, 12, 11)

        result = scraper.check_for_new_messages(tomorrow, fake_gif.url("gif_decisions.html"))

        assert result.new_messages == 0
        assert result.latest_date == TODAY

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
