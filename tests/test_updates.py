"""The update check against a local imitation of GitHub's API (the real one is never asked)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from check_gif import __version__, updates
from check_gif.updates import (
    RELEASES_PAGE_URL,
    Release,
    UpdateCheck,
    UpdateError,
    check_for_update,
    fetch_latest_release,
    load_notified_version,
    parse_version,
    release_page_url,
    save_notified_version,
)
from tests.fake_github_server import RELEASE_PAGE, release


@pytest.fixture(autouse=True)
def english() -> None:
    from check_gif import i18n

    i18n.set_language("en")


class TestParseVersion:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("v2.4.0", (2, 4, 0)),
            ("2.4.0", (2, 4, 0)),
            ("V10.0.1", (10, 0, 1)),
            ("1.0", (1, 0, 0)),
            (" v2.5.0 ", (2, 5, 0)),
        ],
    )
    def test_plain_versions(self, text: str, expected: tuple[int, int, int]) -> None:
        assert parse_version(text) == expected

    @pytest.mark.parametrize("text", ["", "v", "2", "nightly", "v2.5.0-rc1", "2.5.0.dev1", "2.5.0b1", "v2.5.0.1"])
    def test_anything_else_is_not_a_version(self, text: str) -> None:
        assert parse_version(text) is None

    def test_numbers_are_compared_as_numbers_not_text(self) -> None:
        # As text "2.10.0" < "2.9.0".
        assert parse_version("v2.10.0") > parse_version("v2.9.0")

    def test_the_program_version_is_a_plain_version(self) -> None:
        # Otherwise CURRENT_VERSION falls back to 0.0.0 and every release looks newer.
        assert parse_version(__version__) is not None
        assert parse_version(__version__) == updates.CURRENT_VERSION
        assert updates.CURRENT_VERSION > (0, 0, 0)


class TestReleasePageUrl:
    @pytest.mark.parametrize(
        "url",
        [
            RELEASE_PAGE.format(tag="v2.5.0"),
            "https://github.com/olekstomek/scraping-information-from-gif-website/releases/tag/v2.5.0",
            RELEASES_PAGE_URL,
        ],
    )
    def test_this_repositorys_release_pages_are_kept(self, url: str) -> None:
        assert release_page_url(url) == url

    @pytest.mark.parametrize(
        "url",
        [
            None,
            42,
            "",
            "http://github.com/olekstomek/Scraping-information-from-GIF-website/releases/tag/v2.5.0",
            "https://github.com.evil.example/olekstomek/Scraping-information-from-GIF-website/releases/tag/v2.5.0",
            "https://evil.example/olekstomek/Scraping-information-from-GIF-website/releases/tag/v2.5.0",
            "https://user@github.com/olekstomek/Scraping-information-from-GIF-website/releases/tag/v2.5.0",
            "https://github.com:8443/olekstomek/Scraping-information-from-GIF-website/releases/tag/v2.5.0",
            "https://github.com/someone-else/Scraping-information-from-GIF-website/releases/tag/v2.5.0",
            "https://github.com/olekstomek/Scraping-information-from-GIF-website/archive/v2.5.0.zip",
            "https://github.com/olekstomek/other-repo/releases/tag/v2.5.0",
        ],
    )
    def test_anything_else_becomes_the_releases_page(self, url: object) -> None:
        assert release_page_url(url) == RELEASES_PAGE_URL


class TestFetch:
    def test_newer_release_is_found(self, fake_github) -> None:
        fake_github.respond(200, release("v9.1.0"))

        check = check_for_update(fake_github.url)

        assert check.latest == Release((9, 1, 0), "v9.1.0", RELEASE_PAGE.format(tag="v9.1.0"))
        assert check.update_available
        assert check.latest.version_text == "9.1.0"

    def test_only_the_program_version_is_sent(self, fake_github) -> None:
        fake_github.respond(200, release("v9.1.0"))

        fetch_latest_release(fake_github.url)

        ((path, headers),) = fake_github.requests
        assert path == "/repos/olekstomek/Scraping-information-from-GIF-website/releases/latest"
        assert headers["User-Agent"] == f"RDG-Checker/{__version__}"
        assert headers["Accept"] == "application/vnd.github+json"
        assert not {"Authorization", "Cookie"} & set(headers)

    def test_default_url_is_this_repositorys_latest_release(self) -> None:
        assert updates.DEFAULT_URL == (
            "https://api.github.com/repos/olekstomek/Scraping-information-from-GIF-website/releases/latest"
        )

    @pytest.mark.parametrize("tag", [__version__, f"v{__version__}", "v1.0.1", "1.0.1"])
    def test_same_or_older_version_is_no_update(self, fake_github, tag: str) -> None:
        fake_github.respond(200, release(tag))

        check = check_for_update(fake_github.url)

        assert check.latest is not None
        assert not check.update_available

    def test_a_development_version_newer_than_the_release_is_no_update(self, fake_github) -> None:
        fake_github.respond(200, release("v2.4.0"))

        assert not check_for_update(fake_github.url, current=(2, 5, 0)).update_available

    def test_no_releases_is_not_an_error(self, fake_github) -> None:
        # The fake server starts as GitHub answers for a repository without releases.
        check = check_for_update(fake_github.url)

        assert check == UpdateCheck(None)
        assert not check.update_available

    @pytest.mark.parametrize(
        "body",
        [
            release("v9.0.0", prerelease=True),
            release("v9.0.0", draft=True),
            release("v9.0.0-rc1"),
            release("nightly"),
        ],
    )
    def test_prereleases_drafts_and_odd_tags_are_ignored(self, fake_github, body: dict) -> None:
        fake_github.respond(200, body)

        assert fetch_latest_release(fake_github.url) is None

    def test_a_foreign_release_link_is_replaced(self, fake_github) -> None:
        fake_github.respond(200, release("v9.0.0", html_url="https://evil.example/download.exe"))

        assert fetch_latest_release(fake_github.url).page_url == RELEASES_PAGE_URL

    def test_rate_limit_is_explained(self, fake_github) -> None:
        fake_github.respond(403, {"message": "API rate limit exceeded"}, {"X-RateLimit-Remaining": "0"})

        with pytest.raises(UpdateError, match="limits the number of checks"):
            fetch_latest_release(fake_github.url)

    @pytest.mark.parametrize(
        ("status", "body"),
        [
            (500, {"message": "Server Error"}),
            (403, {"message": "Forbidden"}),
            (200, b"<html>not json</html>"),
            (200, b"\xff\xfe"),
            (200, ["v9.0.0"]),
            (200, {"name": "no tag"}),
            (200, {"tag_name": 9}),
        ],
    )
    def test_unexpected_answers_are_errors(self, fake_github, status: int, body: object) -> None:
        fake_github.respond(status, body)

        with pytest.raises(UpdateError):
            fetch_latest_release(fake_github.url)

    def test_a_huge_answer_is_not_read(self, fake_github, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(updates, "MAX_RESPONSE_BYTES", 1000)
        fake_github.respond(200, release("v9.0.0", body="x" * 5000))

        with pytest.raises(UpdateError, match="unexpected answer"):
            fetch_latest_release(fake_github.url)

    def test_timeout(self, fake_github) -> None:
        fake_github.respond(200, release("v9.0.0"))
        fake_github.delay = 1.0

        with pytest.raises(UpdateError, match="GitHub cannot be reached") as error:
            fetch_latest_release(fake_github.url, timeout=0.2)
        # The message is for the user: no address, no socket details (those go to the log).
        assert str(error.value) == "GitHub cannot be reached. Check the internet connection."

    def test_an_error_status_is_named(self, fake_github) -> None:
        fake_github.respond(500, {"message": "Server Error"})

        with pytest.raises(UpdateError) as error:
            fetch_latest_release(fake_github.url)
        assert str(error.value) == "GitHub answered with an error (HTTP 500)."

    def test_no_server(self) -> None:
        with pytest.raises(UpdateError):
            fetch_latest_release("http://127.0.0.1:9/releases/latest", timeout=1)


class TestNotifiedVersion:
    def test_round_trip(self, tmp_path: Path) -> None:
        path = tmp_path / "updates.json"

        save_notified_version(path, (2, 5, 0))

        assert json.loads(path.read_text(encoding="utf-8")) == {"version": 1, "notified_version": "2.5.0"}
        assert load_notified_version(path) == (2, 5, 0)

    def test_missing_file(self, tmp_path: Path) -> None:
        assert load_notified_version(tmp_path / "updates.json") is None

    @pytest.mark.parametrize(
        "content",
        [
            "not json",
            "[]",
            '{"version": 2, "notified_version": "2.5.0"}',
            '{"version": 1, "notified_version": 250}',
            '{"version": 1, "notified_version": "soon"}',
        ],
    )
    def test_unreadable_file_is_ignored(self, tmp_path: Path, content: str) -> None:
        path = tmp_path / "updates.json"
        path.write_text(content, encoding="utf-8")

        assert load_notified_version(path) is None
