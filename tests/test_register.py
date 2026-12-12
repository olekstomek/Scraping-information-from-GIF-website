from datetime import date, datetime

import pytest

from check_gif import i18n, register
from check_gif.register import (
    CheckResult,
    Decision,
    LastSeen,
    Product,
    Reason,
    RegisterError,
    Seen,
    Validators,
)
from tests.conftest import TODAY
from tests.fake_gif_server import FIXTURES, render

YESTERDAY = date(2026, 12, 9)
# Keys of the decisions in tests/fixtures/register.xml, in the order of the file.
FLUCINAR = "E28E709B-7DFD-444E-99B2-3FAB8F852773"
ESOTKALENO = "225AF38D-E16B-48A6-85E0-EAA68E2E22CC"
KROPLE_WITHDRAWAL = "0476A61D-C72D-4875-89A6-543C51A82B34"
KROPLE_BAN = "FA1E89D8-5FFD-4CD4-BA5E-246EAEDDDF65"
SLOW_MAG = "EF4BFBD7-B5CD-45AD-871C-54B7291A83CA"
LATE_ENTRY = "11111111-2222-3333-4444-555555555555"
ALL_KEYS = frozenset({FLUCINAR, ESOTKALENO, KROPLE_WITHDRAWAL, KROPLE_BAN, SLOW_MAG, LATE_ENTRY})


@pytest.fixture(autouse=True)
def english() -> None:
    """These tests check the English texts; test_i18n.py and the GUI tests cover Polish."""
    i18n.set_language("en")


def fixture(name: str, today: date = TODAY) -> bytes:
    return render((FIXTURES / name).read_text(encoding="utf-8"), today).encode("utf-8")


def decision(key: str, issued: date = TODAY, title: str = "") -> Decision:
    return Decision(key, issued, reasons=(Reason("Wycofanie z obrotu", (Product(title or key),)),))


def keys(result: CheckResult) -> list[str]:
    return [n.decision.key for n in result.new_decisions]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2026-12-10", date(2026, 12, 10)),
        ("  2026-12-10\n", date(2026, 12, 10)),
        ("2026-12-10T00:00:00", date(2026, 12, 10)),
        ("10.12.2026", date(2026, 12, 10)),
        ("10.12.2026 r.", date(2026, 12, 10)),
        ("", None),
        ("wczoraj", None),
        ("2026-13-45", None),
    ],
)
def test_parse_date(text: str, expected: date | None) -> None:
    assert register.parse_date(text) == expected


class TestParseRegister:
    def test_reads_every_decision_in_file_order(self) -> None:
        decisions = register.parse_register(fixture("register.xml"))

        assert [(d.key, d.issued, d.number) for d in decisions] == [
            (FLUCINAR, date(2019, 1, 4), "1/WC/2019"),
            (ESOTKALENO, YESTERDAY, "25/WS/2026"),
            (KROPLE_WITHDRAWAL, TODAY, "70/WC/ZW/2026"),
            (KROPLE_BAN, TODAY, "70/WC/ZW/2026"),
            (SLOW_MAG, TODAY, "71/WC/ZW/2026"),
            (LATE_ENTRY, date(2019, 2, 11), "Decyzja"),
        ]

    def test_reads_reasons_and_products(self) -> None:
        slow_mag = register.parse_register(fixture("register.xml"))[4]

        product = Product(
            "Slow-Mag B6", "535 mg + 5 mg", "Tabletki dojelitowe", "ETHIFARM Sp. z o.o. Spółka Komandytowa"
        )
        assert slow_mag.reasons == (Reason("Wycofanie z obrotu", (product,)), Reason("Zakaz wprowadzania", (product,)))
        assert slow_mag.link == f"https://rdg.ezdrowie.gov.pl/pobierz-decyzje/{SLOW_MAG}"

    def test_two_reasons_for_one_product_make_one_title(self) -> None:
        slow_mag = register.parse_register(fixture("register.xml"))[4]

        assert slow_mag.title == "Slow-Mag B6 535 mg + 5 mg, Tabletki dojelitowe"
        assert slow_mag.details == (
            "Wycofanie z obrotu, Zakaz wprowadzania · 71/WC/ZW/2026 · ETHIFARM Sp. z o.o. Spółka Komandytowa"
        )

    def test_title_of_several_products(self) -> None:
        d = Decision(
            "K",
            TODAY,
            reasons=(Reason("Wycofanie z obrotu", (Product("A", "1 mg", "Tabletki", "X"), Product("B", holder="X"))),),
        )

        assert d.title == "A 1 mg, Tabletki; B"
        assert d.details == "Wycofanie z obrotu · X"

    def test_key_is_upper_case_guid_from_the_link(self) -> None:
        content = fixture("register.xml").replace(SLOW_MAG.encode(), SLOW_MAG.lower().encode())

        assert register.parse_register(content)[4].key == SLOW_MAG

    @pytest.mark.parametrize(
        "link",
        [
            f"https://rdg.ezdrowie.gov.pl/pobierz-decyzje/{SLOW_MAG}?lang=pl",
            f"https://rdg.ezdrowie.gov.pl/pobierz-decyzje/{SLOW_MAG}/",
            f"https://rdg.ezdrowie.gov.pl/Decision/Download?id={SLOW_MAG.lower()}",
        ],
    )
    def test_key_is_the_guid_wherever_it_is_in_the_link(self, link: str) -> None:
        url = f"https://rdg.ezdrowie.gov.pl/pobierz-decyzje/{SLOW_MAG}".encode()
        content = fixture("register.xml").replace(url, link.encode())

        assert register.parse_register(content)[4].key == SLOW_MAG

    def test_link_without_guid_is_the_key(self) -> None:
        url = f"https://rdg.ezdrowie.gov.pl/pobierz-decyzje/{SLOW_MAG}".encode()
        content = fixture("register.xml").replace(url, b"https://rdg.ezdrowie.gov.pl/pobierz-decyzje/71")

        assert register.parse_register(content)[4].key == "https://rdg.ezdrowie.gov.pl/pobierz-decyzje/71"

    def test_entry_without_link_gets_a_key_from_its_content(self) -> None:
        content = b"""<Decyzje><Decyzja><DataDecyzji>2026-12-10</DataDecyzji><NumerDecyzji>1/WC/2026</NumerDecyzji>
            <Przyczyna><PrzyczynaNazwa>Wycofanie z obrotu</PrzyczynaNazwa>
            <Produkt><NazwaProduktuLeczniczego>A</NazwaProduktuLeczniczego></Produkt></Przyczyna>
            </Decyzja></Decyzje>"""

        assert register.parse_register(content)[0].key == "2026-12-10|1/WC/2026|Wycofanie z obrotu:A"

    def test_entry_with_invalid_date_is_skipped(self) -> None:
        content = fixture("register.xml").replace(b"<DataDecyzji>2019-01-04<", b"<DataDecyzji>brak<")

        assert FLUCINAR not in {d.key for d in register.parse_register(content)}

    def test_default_namespace_is_tolerated(self) -> None:
        content = fixture("register.xml").replace(b"<Decyzje ", b'<Decyzje xmlns="urn:gif" ', 1)

        assert len(register.parse_register(content)) == 6

    def test_dtd_is_rejected(self) -> None:
        """The file comes from the internet: no external entities (XXE), no "billion laughs"."""
        with pytest.raises(RegisterError, match="DTD"):
            register.parse_register(fixture("entities.xml"))

    def test_entities_are_not_expanded_by_the_parser(self) -> None:
        """Defence in depth, below the DOCTYPE check."""
        root = register.etree.fromstring(fixture("entities.xml"), register._PARSER)

        text = "".join(root.itertext())
        assert "lollol" not in text
        assert "&secret;" in text  # left as a reference, the file is never read

    @pytest.mark.parametrize(
        ("name", "message"),
        [
            ("other_root.xml", "Unexpected XML root <Komunikaty>"),
            ("empty_register.xml", "does not contain any decisions"),
            ("truncated.xml", "not valid XML"),
            ("maintenance.html", "not valid XML|Unexpected XML root"),
        ],
    )
    def test_not_a_register(self, name: str, message: str) -> None:
        with pytest.raises(RegisterError, match=message):
            register.parse_register(fixture(name))

    @pytest.mark.parametrize("content", [b"", b"  \n"])
    def test_empty_content(self, content: bytes) -> None:
        with pytest.raises(RegisterError, match="empty"):
            register.parse_register(content)

    def test_errors_are_in_the_current_language(self) -> None:
        i18n.set_language("pl")
        with pytest.raises(RegisterError, match="Plik rejestru jest pusty"):
            register.parse_register(b"")


class TestSummarize:
    def decisions(self) -> list[Decision]:
        return register.parse_register(fixture("register.xml"))

    def test_first_run_reports_only_today(self) -> None:
        result = register.summarize(self.decisions(), TODAY)

        assert keys(result) == [SLOW_MAG, KROPLE_BAN, KROPLE_WITHDRAWAL]
        assert result.seen == Seen(ALL_KEYS)

    def test_newest_first_with_number_within_the_day(self) -> None:
        result = register.summarize(self.decisions(), TODAY)

        assert [(n.number, n.of_day) for n in result.new_decisions] == [(3, 3), (2, 3), (1, 3)]

    def test_nothing_new_when_everything_was_seen(self) -> None:
        assert register.summarize(self.decisions(), TODAY, Seen(ALL_KEYS)).new_decisions == ()

    def test_every_unseen_key_is_new_whatever_its_date(self) -> None:
        """Entries added later with an old date and days the computer was off are not lost."""
        seen = Seen(ALL_KEYS - {ESOTKALENO, LATE_ENTRY})

        result = register.summarize(self.decisions(), TODAY, seen)

        assert keys(result) == [ESOTKALENO, LATE_ENTRY]

    def test_same_decision_number_twice_is_two_items(self) -> None:
        """NumerDecyzji is not unique: the second entry of 70/WC/ZW/2026 is still reported."""
        result = register.summarize(self.decisions(), TODAY, Seen(ALL_KEYS - {KROPLE_BAN}))

        assert keys(result) == [KROPLE_BAN]

    def test_seen_keeps_keys_no_longer_in_the_register(self) -> None:
        result = register.summarize(self.decisions(), TODAY, Seen(ALL_KEYS | {"OLD"}))

        assert result.seen == Seen(ALL_KEYS | {"OLD"})

    def test_partial_register_does_not_make_its_missing_decisions_new_later(self) -> None:
        """A download that misses entries, then the full file again: nothing is reported twice."""
        decisions = self.decisions()
        partial = register.summarize(decisions[-2:], TODAY, Seen(ALL_KEYS))

        full = register.summarize(decisions, TODAY, partial.seen)

        assert partial.new_decisions == ()
        assert full.new_decisions == ()

    def test_changed_keys_are_not_all_reported(self) -> None:
        """E.g. a new link format: less than half of the register matches the stored keys, so
        the check behaves like a first run instead of reporting years of decisions."""
        content = fixture("register.xml").replace(b"/pobierz-decyzje/", b"/decyzja?id=")
        old = Seen(frozenset(key.lower() + "-old" for key in ALL_KEYS))

        result = register.summarize(register.parse_register(content), TODAY, old)

        assert keys(result) == [SLOW_MAG, KROPLE_BAN, KROPLE_WITHDRAWAL]
        assert result.seen == Seen(ALL_KEYS | old.keys)

    def test_some_new_keys_are_reported_normally(self) -> None:
        """Exactly half of the register unseen is still within the guard: all of it is reported."""
        seen = Seen(frozenset({FLUCINAR, ESOTKALENO, LATE_ENTRY}))

        result = register.summarize(self.decisions(), TODAY, seen)

        assert keys(result) == [SLOW_MAG, KROPLE_BAN, KROPLE_WITHDRAWAL]

    def test_marker_of_the_html_version_is_migrated(self) -> None:
        """The old last_seen.json said: newest reported day = yesterday, 1 item that day."""
        result = register.summarize(self.decisions(), TODAY, LastSeen(YESTERDAY, 1))

        assert keys(result) == [SLOW_MAG, KROPLE_BAN, KROPLE_WITHDRAWAL]
        assert result.seen == Seen(ALL_KEYS)

    def test_migration_reports_later_items_of_the_last_day(self) -> None:
        result = register.summarize(self.decisions(), TODAY, LastSeen(TODAY, 2))

        assert keys(result) == [SLOW_MAG]


class TestIgnoredKinds:
    @staticmethod
    def decision(key: str, *kinds: str) -> Decision:
        return Decision(key, TODAY, reasons=tuple(Reason(kind, (Product(key),)) for kind in kinds))

    def test_ignored_kinds_are_not_reported_but_remembered(self) -> None:
        decisions = register.parse_register(fixture("register.xml"))

        result = register.summarize(decisions, TODAY, None, ["Zakaz wprowadzania"])

        # Slow-Mag has a withdrawal too, so it stays; the ban-only entry is dropped.
        assert keys(result) == [SLOW_MAG, KROPLE_WITHDRAWAL]
        assert result.seen == Seen(ALL_KEYS)

    def test_counter_counts_only_wanted_decisions(self) -> None:
        decisions = register.parse_register(fixture("register.xml"))

        result = register.summarize(decisions, TODAY, None, ["Zakaz wprowadzania"])

        assert [(n.number, n.of_day) for n in result.new_decisions] == [(2, 2), (1, 2)]

    def test_counter_counts_wanted_decisions_already_seen(self) -> None:
        decisions = [
            self.decision("A", "Wycofanie z obrotu"),
            self.decision("B", "Wstrzymanie reklam"),
            self.decision("C", "Wycofanie z obrotu"),
        ]

        result = register.summarize(decisions, TODAY, Seen(frozenset({"A", "B"})), ["Wstrzymanie reklam"])

        assert [(n.decision.key, n.number, n.of_day) for n in result.new_decisions] == [("C", 2, 2)]

    def test_decision_with_several_kinds_is_wanted_if_any_kind_is(self) -> None:
        both = self.decision("A", "Wycofanie z obrotu", "Zakaz wprowadzania")

        assert register.is_wanted(both, ["Zakaz wprowadzania"])
        assert not register.is_wanted(both, ["Zakaz wprowadzania", "Wycofanie z obrotu"])

    def test_unknown_kind_and_decision_without_kind_are_wanted(self) -> None:
        ignored = ["Wycofanie z obrotu", "Wstrzymanie reklam"]

        assert register.is_wanted(self.decision("A", "Nowy rodzaj decyzji"), ignored)
        assert register.is_wanted(self.decision("B"), ignored)

    def test_case_and_spaces_do_not_matter(self) -> None:
        assert not register.is_wanted(self.decision("A", "Wycofanie  z Obrotu "), ["wycofanie z obrotu"])

    def test_last_seen_marker_counts_all_entries_of_the_day(self) -> None:
        """A v2.1 marker counted every row of the day, whatever its kind."""
        decisions = [
            self.decision("A", "Wstrzymanie reklam"),
            self.decision("B", "Wycofanie z obrotu"),
            self.decision("C", "Wycofanie z obrotu"),
        ]

        result = register.summarize(decisions, TODAY, LastSeen(TODAY, 2), ["Wstrzymanie reklam"])

        assert [(n.decision.key, n.number, n.of_day) for n in result.new_decisions] == [("C", 2, 2)]


class TestAgainstFakeGifServer:
    """End-to-end over real HTTP, but only to the local fake server."""

    def test_new_decisions_today(self, fake_gif) -> None:
        before = datetime.now()

        result = register.check_for_new_messages(TODAY, fake_gif.url("register.xml"))

        assert keys(result) == [SLOW_MAG, KROPLE_BAN, KROPLE_WITHDRAWAL]
        assert result.seen == Seen(ALL_KEYS)
        assert before <= result.checked_at <= datetime.now()
        assert result.today == TODAY

    def test_nothing_new_next_day_when_already_seen(self, fake_gif) -> None:
        result = register.check_for_new_messages(date(2026, 12, 11), fake_gif.url("register.xml"), Seen(ALL_KEYS))

        assert result.new_decisions == ()

    def test_unchanged_register_is_not_downloaded_again(self, fake_gif) -> None:
        url = fake_gif.url("register.xml")
        first = register.check_for_new_messages(TODAY, url)
        assert first.validators.etag

        second = register.check_for_new_messages(TODAY, url, first.seen, validators=first.validators)

        assert fake_gif.requests[-1][1]["If-None-Match"] == first.validators.etag
        assert second.new_decisions == ()
        assert second.seen == first.seen
        assert second.validators == first.validators

    def test_changed_register_is_downloaded(self, fake_gif) -> None:
        stale = Validators(etag='"something-else"')

        result = register.check_for_new_messages(
            TODAY, fake_gif.url("register.xml"), Seen(frozenset()), validators=stale
        )

        assert result.new_messages == 6
        assert result.validators != stale

    def test_validators_are_not_sent_without_a_marker(self, fake_gif) -> None:
        """On the first run there is nothing to compare an unchanged file with."""
        register.check_for_new_messages(TODAY, fake_gif.url("register.xml"), None, validators=Validators(etag='"x"'))

        assert "If-None-Match" not in fake_gif.requests[-1][1]

    def test_sends_user_agent_and_timeout(self, fake_gif, monkeypatch) -> None:
        import requests

        seen = {}
        real_get = requests.Session.get

        def spy(self, url, **kwargs):
            seen.update(kwargs)
            return real_get(self, url, **kwargs)

        monkeypatch.setattr(requests.Session, "get", spy)
        register.fetch_register(fake_gif.url("register.xml"))

        assert seen["headers"]["User-Agent"].startswith("RDG-Checker/")
        assert seen["timeout"] == register.TIMEOUT

    @pytest.mark.parametrize("status", [404, 500, 503])
    def test_http_error_raises_register_error(self, fake_gif, status: int) -> None:
        with pytest.raises(RegisterError, match=str(status)):
            register.check_for_new_messages(TODAY, fake_gif.url(f"status/{status}"))

    def test_unexpected_not_modified_raises(self, fake_gif) -> None:
        with pytest.raises(RegisterError, match="304"):
            register.check_for_new_messages(TODAY, fake_gif.url("status/304"))

    def test_maintenance_page_raises(self, fake_gif) -> None:
        with pytest.raises(RegisterError):
            register.check_for_new_messages(TODAY, fake_gif.url("maintenance.html"))

    def test_too_big_content_length_raises(self, fake_gif, monkeypatch) -> None:
        monkeypatch.setattr(register, "MAX_DOWNLOAD_BYTES", 100)

        with pytest.raises(RegisterError, match="larger than 100 bytes"):
            register.fetch_register(fake_gif.url("register.xml"))

    def test_too_big_body_without_content_length_raises(self, monkeypatch) -> None:
        monkeypatch.setattr(register, "MAX_DOWNLOAD_BYTES", 100)

        class Response:
            headers: dict[str, str] = {}

            def iter_content(self, chunk_size: int):
                yield b"x" * 60
                yield b"x" * 60

        with pytest.raises(RegisterError, match="larger than 100 bytes"):
            register._read_limited(Response(), "http://example.invalid/")

    def test_timeout_raises_register_error(self, fake_gif) -> None:
        with pytest.raises(RegisterError, match="Cannot download"):
            register.fetch_register(fake_gif.url("slow"), timeout=0.2)

    def test_connection_refused_raises_register_error(self) -> None:
        import socket

        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            free_port = s.getsockname()[1]

        with pytest.raises(RegisterError):
            register.fetch_register(f"http://127.0.0.1:{free_port}/", timeout=1)


@pytest.mark.parametrize(("variable", "attribute"), [("CHECK_GIF_URL", "URL"), ("CHECK_GIF_PAGE_URL", "PAGE_URL")])
def test_urls_can_be_overridden_by_env(variable: str, attribute: str) -> None:
    # In a child process: reloading the module here would create a second copy of its classes.
    import os
    import subprocess
    import sys

    def read(env: dict[str, str]) -> str:
        code = f"from check_gif import register; print(register.{attribute})"
        return subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True).stdout

    clean = {k: v for k, v in os.environ.items() if not k.startswith("CHECK_GIF_")}
    assert read(clean | {variable: "http://127.0.0.1:9/test.xml"}).strip() == "http://127.0.0.1:9/test.xml"
    assert read(clean).strip() == getattr(register, f"DEFAULT_{attribute}")


class TestRecentDecisions:
    def test_newest_first_and_later_in_the_file_first_on_the_same_day(self) -> None:
        decisions = [decision("a", date(2026, 12, 9)), decision("b"), decision("c"), decision("d", date(2026, 1, 1))]

        assert [d.key for d in register.recent_decisions(decisions)] == ["c", "b", "a", "d"]

    def test_limited(self) -> None:
        decisions = [decision(str(i), date(2026, 1, 1 + i)) for i in range(10)]

        assert [d.key for d in register.recent_decisions(decisions, limit=3)] == ["9", "8", "7"]

    def test_a_key_listed_twice_is_reported_once(self) -> None:
        decisions = register.parse_register(fixture("duplicate_key.xml"))

        result = register.summarize(decisions, TODAY, Seen(ALL_KEYS - {SLOW_MAG}))

        assert [n.decision.key for n in result.new_decisions] == [SLOW_MAG]

    def test_a_key_listed_twice_is_listed_once(self) -> None:
        decisions = [decision("a", date(2026, 12, 9)), decision("b"), decision("a", date(2026, 12, 9))]

        assert [d.key for d in register.recent_decisions(decisions)] == ["b", "a"]
        assert [d.key for d in register.recent_decisions(decisions, limit=1)] == ["b"]

    def test_switched_off_kinds_are_left_out(self) -> None:
        result = register.summarize(
            register.parse_register(fixture("register.xml")), TODAY, ignored_kinds=["Wycofanie z obrotu"]
        )

        recent = register.recent_decisions(result.decisions, ["Wycofanie z obrotu"])
        assert recent
        assert all(any(kind != "Wycofanie z obrotu" for kind in d.kinds) for d in recent)

    def test_summarize_lists_recent_ones_even_when_nothing_is_new(self) -> None:
        decisions = register.parse_register(fixture("register.xml"))

        result = register.summarize(decisions, TODAY, Seen(ALL_KEYS))

        assert result.new_messages == 0
        assert [d.key for d in register.recent_decisions(result.decisions)][:3] == [
            SLOW_MAG,
            KROPLE_BAN,
            KROPLE_WITHDRAWAL,
        ]
