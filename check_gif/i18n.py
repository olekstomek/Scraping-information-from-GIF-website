"""Texts of the user interface in every supported language.

A message catalog is a plain dict ``key -> text`` per language; ``tr(key, **values)`` returns the
text in the current language with ``str.format`` placeholders filled in. tests/test_i18n.py checks
that every catalog has the same keys and the same placeholders, so a text cannot be missing in one
language.

Names of the kinds of decision (``<PrzyczynaNazwa>``) come from the register and are not translated.

The current language is one global value: the app has one window and one user. The app sets it
from the settings (``set_language``); a check running in the worker thread only reads it.
"""

from __future__ import annotations

from string import Formatter

DEFAULT_LANGUAGE = "pl"

# Shown in the settings in their own language, so the user finds theirs whatever is set now.
LANGUAGE_NAMES = {
    "pl": "Polski",
    "en": "English",
}

# "30,00 min" in Polish, "30.00 minutes" in English.
DECIMAL_SEPARATORS = {
    "pl": ",",
    "en": ".",
}

CATALOGS: dict[str, dict[str, str]] = {
    "en": {
        # main window
        "status.none": "No new messages",
        "status.new.one": "1 new message on GIF website!",
        "status.new.few": "{count} new messages on GIF website!",
        "status.new.many": "{count} new messages on GIF website!",
        "status.failed": "Check failed",
        "last_check": "Last check new information: {time}",
        "last_check.never": "-",
        "button.check": "Check new communicates",
        "countdown.disabled": "Automatic checking disabled",
        "countdown.checking": "Checking new information on GIF website...",
        "countdown.remaining": "Time to automate check: {seconds} seconds ({minutes} minutes)",
        "filter.warning": (
            "⚠ Filtered: not all decisions are reported, only these kinds chosen in the settings: "
            "{kinds} (and kinds GIF may add in the future)."
        ),
        "filter.no_known_kinds": "(none of the known kinds)",
        # menu and dialogs
        "menu.options": "Options",
        "menu.settings": "Settings",
        "menu.exit": "Exit",
        "menu.about": "About",
        "about.title": "Information",
        "about.text": (
            "The program checks the register of decisions of GIF (Main Pharmaceutical Inspectorate) "
            "and informs about new decisions.\nSource code: {url}"
        ),
        "quit.title": "Quit",
        "quit.text": "Do you really wish to quit?",
        "error.title": "Error",
        "error.download": "Problem with downloading information from the site:\n{error}",
        # new decisions window
        "decisions.title": "New messages in GIF",
        "decisions.header": "New decisions in the register of Główny Inspektorat Farmaceutyczny (GIF):",
        "decisions.open_page": "Open register page",
        "decisions.close": "Close",
        "decisions.download": "Download decision",
        "decisions.more": "… and {count} more (see the register page).",
        "decisions.no_product_name": "(no product name)",
        "counter": "({number}/{of_day} {when}{found})",
        "counter.today": "today",
        "counter.yesterday": "yesterday",
        "counter.on_day": "on {day}",
        "counter.found_at": ", found at {time}",
        # list of recent decisions in the main window
        "list.header": "Recent decisions in the register",
        "list.date": "Date",
        "list.kind": "Kind of decision",
        "list.product": "Product",
        "list.number": "Number",
        "list.empty": "The list appears after the first successful check.",
        "list.download": "Download decision",
        "list.open_page": "Open register",
        # tray icon
        "tray.tooltip": "Check_GIF",
        "tray.tooltip.new.one": "Check_GIF: 1 new decision",
        "tray.tooltip.new.few": "Check_GIF: {count} new decisions",
        "tray.tooltip.new.many": "Check_GIF: {count} new decisions",
        "tray.show": "Show window",
        "tray.check": "Check now",
        # desktop notifications
        "toast.title.one": "New GIF decision",
        "toast.title.few": "{count} new GIF decisions",
        "toast.title.many": "{count} new GIF decisions",
        "toast.more": "… and {count} more",
        "toast.download": "Download decision",
        "toast.show_list": "Show list",
        "toast.open_register": "Open register",
        "toast.hidden.title": "Check_GIF is still running",
        "toast.hidden": "The program keeps checking in the background. Click its icon in the tray to open the window.",
        # settings window
        "settings.title": "Settings",
        "settings.automatic": "Automatic checking:",
        "settings.automatic.on": "Turn ON automatic checking",
        "settings.automatic.off": "Turn OFF automatic checking",
        "settings.interval": "Frequency of checking (in seconds from {min} to {max}):",
        "settings.after_manual": "After checking manually:",
        "settings.after_manual.reset": "New time (reset time)",
        "settings.after_manual.continue": "Continue time",
        "settings.confirm_exit": "Confirm exit from application:",
        "settings.yes": "Yes",
        "settings.no": "No",
        "settings.autostart": "Start with the system:",
        "settings.autostart.box": "Start Check_GIF when I log in",
        "settings.autostart.unsupported": "Not supported on this system",
        "settings.section.checking": "Checking",
        "settings.section.look": "Appearance and language",
        "settings.section.program": "Program",
        "settings.section.kinds": "Notify about decisions",
        "settings.kinds.note": "Kinds of decision GIF adds in the future are always reported.",
        "settings.language": "Language:",
        "settings.theme": "Appearance:",
        "settings.theme.system": "As in the system",
        "settings.theme.light": "Light",
        "settings.theme.dark": "Dark",
        "settings.defaults": "Default settings (no save)",
        "settings.close": "Close settings",
        "settings.save": "Save settings",
        "settings.warning.title": "Warning!",
        "settings.warning.no_kind": (
            "Select at least one kind of decision to be notified about "
            "(to stop the checks, turn off automatic checking)."
        ),
        "settings.warning.not_number": "The value is not a number. The check frequency is set to {interval} seconds.",
        "settings.error.save": "The settings cannot be saved:\n{error}",
        "settings.error.autostart": "The other settings were saved, but autostart cannot be changed:\n{error}",
        "settings.saved.title": "Success",
        "settings.saved": "Settings saved.",
        # errors of the check (register.RegisterError)
        "register.download_failed": "Cannot download {url}: {error}",
        "register.not_modified": "Cannot download {url}: unexpected HTTP 304 Not Modified",
        "register.too_big": "Cannot download {url}: the file is larger than {limit} bytes",
        "register.empty": "The register file is empty",
        "register.invalid_xml": "The register is not valid XML: {error}",
        "register.dtd": "The register contains a DTD (<!DOCTYPE ...>), which is not allowed",
        "register.unexpected_root": "Unexpected XML root <{root}> - did the export format change?",
        "register.no_decisions": "The register does not contain any decisions - did the export format change?",
    },
    "pl": {
        # main window
        "status.none": "Brak nowych komunikatów",
        "status.new.one": "1 nowy komunikat na stronie GIF!",
        "status.new.few": "{count} nowe komunikaty na stronie GIF!",
        "status.new.many": "{count} nowych komunikatów na stronie GIF!",
        "status.failed": "Sprawdzanie nie powiodło się",
        "last_check": "Ostatnie sprawdzenie: {time}",
        "last_check.never": "-",
        "button.check": "Sprawdź nowe komunikaty",
        "countdown.disabled": "Automatyczne sprawdzanie wyłączone",
        "countdown.checking": "Sprawdzanie nowych informacji na stronie GIF...",
        "countdown.remaining": "Do automatycznego sprawdzenia: {seconds} s ({minutes} min)",
        "filter.warning": (
            "⚠ Filtr: nie wszystkie decyzje są zgłaszane, tylko te rodzaje wybrane w ustawieniach: "
            "{kinds} (oraz rodzaje, które GIF może dodać w przyszłości)."
        ),
        "filter.no_known_kinds": "(żaden ze znanych rodzajów)",
        # menu and dialogs
        "menu.options": "Opcje",
        "menu.settings": "Ustawienia",
        "menu.exit": "Zakończ",
        "menu.about": "O programie",
        "about.title": "Informacja",
        "about.text": (
            "Program sprawdza rejestr decyzji GIF (Głównego Inspektoratu Farmaceutycznego) "
            "i informuje o nowych decyzjach.\nKod źródłowy: {url}"
        ),
        "quit.title": "Zakończ",
        "quit.text": "Czy na pewno chcesz zakończyć program?",
        "error.title": "Błąd",
        "error.download": "Problem z pobraniem informacji ze strony:\n{error}",
        # new decisions window
        "decisions.title": "Nowe komunikaty GIF",
        "decisions.header": "Nowe decyzje w rejestrze Głównego Inspektoratu Farmaceutycznego (GIF):",
        "decisions.open_page": "Otwórz stronę rejestru",
        "decisions.close": "Zamknij",
        "decisions.download": "Pobierz decyzję",
        "decisions.more": "… i jeszcze {count} (zobacz stronę rejestru).",
        "decisions.no_product_name": "(brak nazwy produktu)",
        "counter": "({number}/{of_day} {when}{found})",
        "counter.today": "dzisiaj",
        "counter.yesterday": "wczoraj",
        "counter.on_day": "z dnia {day}",
        "counter.found_at": ", znaleziono o {time}",
        # list of recent decisions in the main window
        "list.header": "Ostatnie decyzje w rejestrze",
        "list.date": "Data",
        "list.kind": "Rodzaj decyzji",
        "list.product": "Produkt",
        "list.number": "Numer",
        "list.empty": "Lista pojawi się po pierwszym udanym sprawdzeniu.",
        "list.download": "Pobierz decyzję",
        "list.open_page": "Otwórz rejestr",
        # tray icon
        "tray.tooltip": "Check_GIF",
        "tray.tooltip.new.one": "Check_GIF: 1 nowa decyzja",
        "tray.tooltip.new.few": "Check_GIF: {count} nowe decyzje",
        "tray.tooltip.new.many": "Check_GIF: {count} nowych decyzji",
        "tray.show": "Pokaż okno",
        "tray.check": "Sprawdź teraz",
        # desktop notifications
        "toast.title.one": "Nowa decyzja GIF",
        "toast.title.few": "{count} nowe decyzje GIF",
        "toast.title.many": "{count} nowych decyzji GIF",
        "toast.more": "… i jeszcze {count}",
        "toast.download": "Pobierz decyzję",
        "toast.show_list": "Pokaż listę",
        "toast.open_register": "Otwórz rejestr",
        "toast.hidden.title": "Check_GIF działa dalej",
        "toast.hidden": "Program sprawdza rejestr w tle. Kliknij jego ikonę w zasobniku, aby otworzyć okno.",
        # settings window
        "settings.title": "Ustawienia",
        "settings.automatic": "Automatyczne sprawdzanie:",
        "settings.automatic.on": "Włącz automatyczne sprawdzanie",
        "settings.automatic.off": "Wyłącz automatyczne sprawdzanie",
        "settings.interval": "Częstotliwość sprawdzania (w sekundach od {min} do {max}):",
        "settings.after_manual": "Po ręcznym sprawdzeniu:",
        "settings.after_manual.reset": "Odliczaj od nowa",
        "settings.after_manual.continue": "Kontynuuj odliczanie",
        "settings.confirm_exit": "Potwierdzaj zamknięcie programu:",
        "settings.yes": "Tak",
        "settings.no": "Nie",
        "settings.autostart": "Uruchamiaj razem z systemem:",
        "settings.autostart.box": "Uruchom Check_GIF po zalogowaniu",
        "settings.autostart.unsupported": "Nieobsługiwane w tym systemie",
        "settings.section.checking": "Sprawdzanie",
        "settings.section.look": "Wygląd i język",
        "settings.section.program": "Program",
        "settings.section.kinds": "Powiadamiaj o decyzjach",
        "settings.kinds.note": "Rodzaje decyzji, które GIF doda w przyszłości, są zawsze zgłaszane.",
        "settings.language": "Język:",
        "settings.theme": "Wygląd:",
        "settings.theme.system": "Jak w systemie",
        "settings.theme.light": "Jasny",
        "settings.theme.dark": "Ciemny",
        "settings.defaults": "Ustawienia domyślne (bez zapisu)",
        "settings.close": "Zamknij ustawienia",
        "settings.save": "Zapisz ustawienia",
        "settings.warning.title": "Uwaga!",
        "settings.warning.no_kind": (
            "Zaznacz co najmniej jeden rodzaj decyzji, o którym chcesz być powiadamiany "
            "(aby wstrzymać sprawdzanie, wyłącz automatyczne sprawdzanie)."
        ),
        "settings.warning.not_number": (
            "Podana wartość nie jest liczbą. Częstotliwość sprawdzania ustawiono na {interval} sekund."
        ),
        "settings.error.save": "Nie można zapisać ustawień:\n{error}",
        "settings.error.autostart": (
            "Pozostałe ustawienia zapisano, ale nie można zmienić uruchamiania z systemem:\n{error}"
        ),
        "settings.saved.title": "Sukces",
        "settings.saved": "Ustawienia zapisane.",
        # errors of the check (register.RegisterError)
        "register.download_failed": "Nie można pobrać {url}: {error}",
        "register.not_modified": "Nie można pobrać {url}: nieoczekiwana odpowiedź HTTP 304 Not Modified",
        "register.too_big": "Nie można pobrać {url}: plik jest większy niż {limit} bajtów",
        "register.empty": "Plik rejestru jest pusty",
        "register.invalid_xml": "Rejestr nie jest poprawnym plikiem XML: {error}",
        "register.dtd": "Rejestr zawiera DTD (<!DOCTYPE ...>), co jest niedozwolone",
        "register.unexpected_root": "Nieoczekiwany główny element XML <{root}> - czy zmienił się format eksportu?",
        "register.no_decisions": "Rejestr nie zawiera żadnych decyzji - czy zmienił się format eksportu?",
    },
}

_current = DEFAULT_LANGUAGE


def is_supported(language: object) -> bool:
    return isinstance(language, str) and language in CATALOGS


def set_language(language: str) -> None:
    """Switch the texts to ``language``; an unknown code switches to the default language."""
    global _current
    _current = language if is_supported(language) else DEFAULT_LANGUAGE


def get_language() -> str:
    return _current


def tr(key: str, /, **values: object) -> str:
    """The text ``key`` in the current language. A key missing there falls back to English
    (tests make sure that never happens), an unknown key gives the key itself."""
    text = CATALOGS[_current].get(key) or CATALOGS["en"].get(key, key)
    return text.format(**values) if values else text


def format_decimal(value: float, digits: int = 2) -> str:
    """``value`` with ``digits`` decimal places and the decimal separator of the current language."""
    return f"{value:.{digits}f}".replace(".", DECIMAL_SEPARATORS.get(_current, "."))


def plural_form(count: int, language: str | None = None) -> str:
    """ "one", "few" or "many": the grammatical number to use with ``count``.

    Polish: 1 komunikat, 2-4 / 22-24 / 102-104... komunikaty, otherwise (0, 5-21, 25...) komunikatów.
    English has two forms; "few" and "many" are the same text there.
    """
    if count == 1:
        return "one"
    if (language or _current) == "pl" and count % 10 in (2, 3, 4) and count % 100 not in (12, 13, 14):
        return "few"
    return "many"


def tr_plural(key: str, count: int, /, **values: object) -> str:
    """``tr(f"{key}.{one|few|many}", count=count)``."""
    return tr(f"{key}.{plural_form(count)}", count=count, **values)


def placeholders(text: str) -> set[str]:
    """Names of the ``{...}`` fields of ``text`` (used by the tests)."""
    return {name for _, name, _, _ in Formatter().parse(text) if name is not None}
