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
        "menu.help": "Help",
        "menu.help.guide": "How to use the program",
        "menu.report": "Report a problem…",
        "menu.updates": "Check for updates…",
        "menu.about": "About RDG Checker",
        # about window
        "about.title": "About RDG Checker",
        "about.subtitle": "Register of Decisions of the Chief Pharmaceutical Inspectorate",
        "about.version": "Version {version}",
        "about.description": (
            "Watches the register of decisions of GIF (Chief Pharmaceutical Inspectorate, rdg.ezdrowie.gov.pl) "
            "and lets you know about new decisions on medicinal products."
        ),
        "about.features": (
            "• checks the register's XML export, by default every {default_minutes} minutes\n"
            "• colour-coded list of the newest decisions, download with one click\n"
            "• desktop notifications and a tray icon\n"
            "• choice of the kinds of decision to be notified about\n"
            "• light / dark theme, Polish and English, start with the system\n"
            "• tells you about new versions of the program"
        ),
        "about.environment": "Python {python} · Tk {tk} · {system}",
        "about.license": "MIT License · © 2019 olekstomek",
        "about.source": "Source code (GitHub)",
        "about.report": "Report a problem",
        "about.close": "Close",
        # help window
        "help.title": "Help - how to use RDG Checker",
        "help.report": "Report a problem",
        "help.close": "Close",
        "help.intro.title": "What the program does",
        "help.intro.text": (
            "RDG Checker watches the register of decisions of the Chief Pharmaceutical Inspectorate (GIF) and tells "
            "you when a new decision appears: a withdrawal from the market, a suspension, a ban on placing on the "
            "market, a re-approval or a suspension of advertising. It works in the background, so there is no need "
            "to check the register page yourself."
        ),
        "help.source.title": "Where the data comes from",
        "help.source.text": (
            "The program downloads the XML export of the register "
            '(https://rdg.ezdrowie.gov.pl/Decision/DownloadPublicXml, the same data as the "download XML" button '
            "on the register page). It does not read the web page itself, so a new look of the page does not break "
            "it. Every decision has a unique id; the program remembers the ids it has already reported, so each "
            "decision is reported once, also one published while the computer was off."
        ),
        "help.checking.title": "Checking",
        "help.checking.text": (
            "The register is checked at start and then automatically every {default_minutes} minutes (the default; "
            "from {min_minutes} to {max_minutes} minutes can be set in the settings). The bottom of the main window "
            'shows the time left to the next check, the top when the last check took place. The "Check new '
            'communicates" button checks at once. "N new messages on GIF website!" means that new decisions '
            'were found, "Check failed" that the register could not be downloaded (the details are shown after '
            "a manual check)."
        ),
        "help.list.title": "List of decisions and downloading",
        "help.list.text": (
            "The main window lists the newest decisions (the last {recent} of the kinds you are notified "
            "about) with the "
            "date, kind, product and number. The kind is coloured: withdrawal and ban red, suspension orange, "
            "re-approval green, suspension of advertising grey. Decisions found since the program started are in "
            'bold. Select a decision and click "Download decision" (or double-click it) to open the document '
            'in the browser; "Open register" opens the register page.'
        ),
        "help.notifications.title": "New decisions and notifications",
        "help.notifications.text": (
            'When new decisions are found, the program shows a desktop notification with the buttons "Download '
            'decision" (one decision) or "Show list" (more) and "Open register". Clicking the notification '
            'opens the "New messages in GIF" window, which lists every new decision with its own "Download '
            'decision" button. Where notifications cannot be shown (switched off in the Windows settings, no '
            "notification service on Linux), that window opens right away."
        ),
        "help.tray.title": "Tray icon",
        "help.tray.text": (
            "The program keeps its icon in the system tray (next to the clock). A red dot on it means new decisions "
            "nobody has looked at yet. Closing the main window only hides it in the tray: the checks go on. Click "
            "the icon to open the window; right-click it for a menu (show window, check now, settings, exit). To "
            'quit, use "Exit" in that menu or in "Options". Without a tray (e.g. GNOME without the '
            "AppIndicator extension) the close button quits the program."
        ),
        "help.kinds.title": "Kinds of decision",
        "help.kinds.text": (
            'In the settings ("Notify about decisions") you choose the kinds of decision you want to hear '
            "about; by default all are ticked. A decision with several kinds is reported if any of them is ticked. "
            "While a kind is unticked, an orange warning at the bottom of the main window lists the kinds that are "
            "reported. Decisions of unticked kinds are still remembered, so ticking a kind again does not bring old "
            "ones back. Kinds GIF adds in the future are always reported."
        ),
        "help.settings.title": "Settings",
        "help.settings.text": (
            "In Options > Settings you can turn automatic checking on or off and set how often it runs (in "
            "seconds), choose whether a manual check restarts the countdown and whether to ask before quitting, "
            "and pick the appearance (as in the system, light or dark) and the language (Polski or English). "
            'Changes apply after "Save settings"; "Default settings" fills in the default values (they '
            "need saving too)."
        ),
        "help.autostart.title": "Start with the system",
        "help.autostart.text": (
            'Tick "Start RDG Checker when I log in" in the settings and save: the program then starts in the tray '
            "when you log in (Windows: listed in Task Manager > Startup apps; Linux: ~/.config/autostart). After "
            "moving the program to another folder, tick it and save again."
        ),
        "help.updates.title": "New versions",
        "help.updates.text": (
            "At start and then once a day the program asks GitHub whether a newer version of RDG Checker has been "
            "released (only the version is compared, nothing about you is sent). A new version is announced once, "
            "with a button that opens its release page; nothing is installed automatically. Help > Check for "
            "updates asks right away. The check can be switched off in the settings."
        ),
        "help.files.title": "Where the settings are kept",
        "help.files.text": (
            "The settings (settings.json), the list of decisions already reported (last_seen.json) and the newest "
            "version you have been told about (updates.json) are kept "
            "in:\n{config_dir}"
        ),
        "help.problems.title": "Problems and ideas",
        "help.problems.text": (
            "Something does not work, or you have an idea? Choose Help > Report a problem (or the button below): it "
            "opens the project's issues page on GitHub. Please give the version from Help > About RDG Checker and "
            "describe what happened."
        ),
        "browser.failed.title": "No browser",
        "browser.failed.text": (
            "The browser could not be opened. The address has been copied to the clipboard, "
            "paste it into the browser:\n{url}"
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
        "tray.tooltip": "RDG Checker",
        "tray.tooltip.new.one": "RDG Checker: 1 new decision",
        "tray.tooltip.new.few": "RDG Checker: {count} new decisions",
        "tray.tooltip.new.many": "RDG Checker: {count} new decisions",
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
        "toast.hidden.title": "RDG Checker is still running",
        "toast.hidden": "The program keeps checking in the background. Click its icon in the tray to open the window.",
        "toast.update.title": "RDG Checker {latest} is available",
        "toast.update": "You have version {current}. Download the new one from its release page.",
        "toast.update.open": "Open release page",
        # update check
        "updates.title": "Updates",
        "updates.available": (
            "A new version of RDG Checker is available: {latest} (you have {current}).\n\n"
            "Open its release page to download it?"
        ),
        "updates.up_to_date": "You have the newest version of RDG Checker ({current}).",
        "updates.no_releases": "No version of RDG Checker has been released on GitHub yet. You have {current}.",
        "updates.failed": "Cannot check for updates:\n{error}",
        "updates.error.download": "GitHub cannot be reached. Check the internet connection.",
        "updates.error.status": "GitHub answered with an error (HTTP {status}).",
        "updates.error.unexpected": "Unexpected error ({error}).",
        "updates.error.rate_limit": "GitHub limits the number of checks from this network; try again in an hour.",
        "updates.error.invalid": "GitHub sent an unexpected answer.",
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
        "settings.autostart.box": "Start RDG Checker when I log in",
        "settings.autostart.unsupported": "Not supported on this system",
        "settings.updates": "Updates:",
        "settings.updates.box": "Tell me about new versions of RDG Checker",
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
        "menu.help": "Pomoc",
        "menu.help.guide": "Jak korzystać z programu",
        "menu.report": "Zgłoś problem…",
        "menu.updates": "Sprawdź aktualizacje…",
        "menu.about": "O programie",
        # about window
        "about.title": "O programie RDG Checker",
        "about.subtitle": "Rejestr Decyzji Głównego Inspektoratu Farmaceutycznego",
        "about.version": "Wersja {version}",
        "about.description": (
            "Obserwuje rejestr decyzji GIF (Głównego Inspektoratu Farmaceutycznego, rdg.ezdrowie.gov.pl) "
            "i powiadamia o nowych decyzjach dotyczących produktów leczniczych."
        ),
        "about.features": (
            "• sprawdza eksport XML rejestru, domyślnie co {default_minutes} minut\n"
            "• kolorowa lista najnowszych decyzji, pobieranie jednym kliknięciem\n"
            "• powiadomienia systemowe i ikona w zasobniku\n"
            "• wybór rodzajów decyzji, o których program powiadamia\n"
            "• jasny / ciemny motyw, język polski i angielski, start razem z systemem\n"
            "• informuje o nowych wersjach programu"
        ),
        "about.environment": "Python {python} · Tk {tk} · {system}",
        "about.license": "Licencja MIT · © 2019 olekstomek",
        "about.source": "Kod źródłowy (GitHub)",
        "about.report": "Zgłoś problem",
        "about.close": "Zamknij",
        # help window
        "help.title": "Pomoc - jak korzystać z programu RDG Checker",
        "help.report": "Zgłoś problem",
        "help.close": "Zamknij",
        "help.intro.title": "Do czego służy program",
        "help.intro.text": (
            "RDG Checker obserwuje rejestr decyzji Głównego Inspektoratu Farmaceutycznego (GIF) i powiadamia, gdy "
            "pojawi się nowa decyzja: wycofanie z obrotu, wstrzymanie w obrocie, zakaz wprowadzania do obrotu, "
            "ponowne dopuszczenie do obrotu albo wstrzymanie reklam. Działa w tle, więc nie trzeba samodzielnie "
            "zaglądać na stronę rejestru."
        ),
        "help.source.title": "Skąd pochodzą dane",
        "help.source.text": (
            "Program pobiera eksport XML rejestru (https://rdg.ezdrowie.gov.pl/Decision/DownloadPublicXml, te same "
            "dane co przycisk „pobierz XML” na stronie rejestru). Nie czyta samej strony WWW, więc zmiana jej "
            "wyglądu nie psuje programu. Każda decyzja ma unikalny identyfikator; program pamięta te, które już "
            "zgłosił, dlatego każda decyzja jest zgłaszana raz, także ta opublikowana, gdy komputer był wyłączony."
        ),
        "help.checking.title": "Sprawdzanie",
        "help.checking.text": (
            "Rejestr jest sprawdzany przy starcie, a potem automatycznie co {default_minutes} minut (domyślnie; "
            "w ustawieniach można wybrać od {min_minutes} do {max_minutes} minut). Na dole głównego okna widać czas "
            "do następnego sprawdzenia, na górze, kiedy odbyło się ostatnie. Przycisk „Sprawdź nowe komunikaty” "
            "sprawdza od razu. Napis „N nowych komunikatów na stronie GIF!” oznacza, że znaleziono nowe decyzje, "
            "a „Sprawdzanie nie powiodło się”, że nie udało się pobrać rejestru (szczegóły pojawiają się po "
            "ręcznym sprawdzeniu)."
        ),
        "help.list.title": "Lista decyzji i pobieranie",
        "help.list.text": (
            "Główne okno pokazuje najnowsze decyzje ({recent} ostatnich spośród rodzajów, o których "
            "program powiadamia): "
            "datę, rodzaj, produkt i numer. Rodzaj jest oznaczony kolorem: wycofanie i zakaz na czerwono, "
            "wstrzymanie na pomarańczowo, ponowne dopuszczenie na zielono, wstrzymanie reklam na szaro. Decyzje "
            "znalezione od uruchomienia programu są pogrubione. Zaznacz decyzję i kliknij „Pobierz decyzję” (albo "
            "kliknij ją dwukrotnie), aby otworzyć dokument w przeglądarce; „Otwórz rejestr” otwiera stronę rejestru."
        ),
        "help.notifications.title": "Nowe decyzje i powiadomienia",
        "help.notifications.text": (
            "Gdy pojawią się nowe decyzje, program pokazuje powiadomienie systemowe z przyciskami „Pobierz "
            "decyzję” (jedna decyzja) lub „Pokaż listę” (kilka) oraz „Otwórz rejestr”. Kliknięcie powiadomienia "
            "otwiera okno „Nowe komunikaty GIF” z listą nowych decyzji, każda z własnym przyciskiem „Pobierz "
            "decyzję”. Jeśli powiadomień nie da się pokazać (wyłączone w ustawieniach Windows, brak usługi "
            "powiadomień w Linuksie), to okno otwiera się od razu."
        ),
        "help.tray.title": "Ikona w zasobniku",
        "help.tray.text": (
            "Program trzyma swoją ikonę w zasobniku systemowym (obok zegara). Czerwona kropka na ikonie oznacza "
            "nowe decyzje, których nikt jeszcze nie obejrzał. Zamknięcie głównego okna tylko chowa je do "
            "zasobnika, a sprawdzanie trwa dalej. Kliknij ikonę, aby otworzyć okno; prawy przycisk myszy otwiera "
            "menu (pokaż okno, sprawdź teraz, ustawienia, zakończ). Aby zamknąć program, wybierz „Zakończ” w tym "
            "menu albo w menu „Opcje”. Bez zasobnika (np. GNOME bez rozszerzenia AppIndicator) przycisk zamknięcia "
            "okna kończy program."
        ),
        "help.kinds.title": "Rodzaje decyzji",
        "help.kinds.text": (
            "W ustawieniach („Powiadamiaj o decyzjach”) wybierasz rodzaje decyzji, o których chcesz wiedzieć; "
            "domyślnie zaznaczone są wszystkie. Decyzja z kilkoma rodzajami jest zgłaszana, jeśli zaznaczony jest "
            "którykolwiek z nich. Gdy jakiś rodzaj jest odznaczony, pomarańczowe ostrzeżenie na dole głównego okna "
            "wymienia rodzaje, które są zgłaszane. Decyzje odznaczonych rodzajów i tak są zapamiętywane, więc "
            "ponowne zaznaczenie rodzaju nie przywraca starych decyzji. Rodzaje, które GIF doda w przyszłości, są "
            "zawsze zgłaszane."
        ),
        "help.settings.title": "Ustawienia",
        "help.settings.text": (
            "W menu Opcje > Ustawienia można włączyć lub wyłączyć automatyczne sprawdzanie i ustawić, jak często ma "
            "się odbywać (w sekundach), wybrać, czy ręczne sprawdzenie zaczyna odliczanie od nowa i czy pytać przed "
            "zamknięciem programu, a także wygląd (jak w systemie, jasny, ciemny) i język (polski lub angielski). "
            "Zmiany obowiązują po kliknięciu „Zapisz ustawienia”; „Ustawienia domyślne” wpisuje wartości domyślne "
            "(je też trzeba zapisać)."
        ),
        "help.autostart.title": "Uruchamianie razem z systemem",
        "help.autostart.text": (
            "Zaznacz w ustawieniach „Uruchom RDG Checker po zalogowaniu” i zapisz: program będzie wtedy startował "
            "w zasobniku po zalogowaniu (Windows: widoczny w Menedżerze zadań > Aplikacje autostartu; Linux: "
            "~/.config/autostart). Po przeniesieniu programu do innego folderu zaznacz tę opcję i zapisz ponownie."
        ),
        "help.updates.title": "Nowe wersje",
        "help.updates.text": (
            "Przy starcie, a potem raz na dobę program pyta GitHub, czy wydano nowszą wersję RDG Checker (porównuje "
            "tylko numer wersji, nic o Tobie nie jest wysyłane). O nowej wersji informuje raz, z przyciskiem, który "
            "otwiera stronę wydania; nic nie instaluje się samo. Pomoc > Sprawdź aktualizacje pyta od razu. "
            "Sprawdzanie można wyłączyć w ustawieniach."
        ),
        "help.files.title": "Gdzie są zapisywane ustawienia",
        "help.files.text": (
            "Ustawienia (settings.json), lista już zgłoszonych decyzji (last_seen.json) i ostatnia wersja, o której "
            "program informował (updates.json), są zapisane w katalogu:"
            "\n{config_dir}"
        ),
        "help.problems.title": "Problemy i pomysły",
        "help.problems.text": (
            "Coś nie działa albo masz pomysł na zmianę? Wybierz Pomoc > Zgłoś problem (lub przycisk poniżej): "
            "otworzy się strona zgłoszeń (Issues) projektu na GitHubie. Podaj wersję z okna Pomoc > O programie "
            "i opisz, co się stało."
        ),
        "browser.failed.title": "Brak przeglądarki",
        "browser.failed.text": (
            "Nie udało się otworzyć przeglądarki. Adres został skopiowany do schowka, wklej go w przeglądarce:\n{url}"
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
        "tray.tooltip": "RDG Checker",
        "tray.tooltip.new.one": "RDG Checker: 1 nowa decyzja",
        "tray.tooltip.new.few": "RDG Checker: {count} nowe decyzje",
        "tray.tooltip.new.many": "RDG Checker: {count} nowych decyzji",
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
        "toast.hidden.title": "RDG Checker działa dalej",
        "toast.hidden": "Program sprawdza rejestr w tle. Kliknij jego ikonę w zasobniku, aby otworzyć okno.",
        "toast.update.title": "Dostępny RDG Checker {latest}",
        "toast.update": "Masz wersję {current}. Nową pobierzesz ze strony wydania.",
        "toast.update.open": "Otwórz stronę wydania",
        # sprawdzanie aktualizacji
        "updates.title": "Aktualizacje",
        "updates.available": (
            "Dostępna jest nowa wersja RDG Checker: {latest} (masz {current}).\n\n"
            "Otworzyć stronę wydania, aby ją pobrać?"
        ),
        "updates.up_to_date": "Masz najnowszą wersję RDG Checker ({current}).",
        "updates.no_releases": "Na GitHubie nie wydano jeszcze żadnej wersji RDG Checker. Masz wersję {current}.",
        "updates.failed": "Nie można sprawdzić aktualizacji:\n{error}",
        "updates.error.download": "Brak połączenia z GitHubem. Sprawdź połączenie z internetem.",
        "updates.error.status": "GitHub zwrócił błąd (HTTP {status}).",
        "updates.error.unexpected": "Nieoczekiwany błąd ({error}).",
        "updates.error.rate_limit": "GitHub ogranicza liczbę zapytań z tej sieci; spróbuj ponownie za godzinę.",
        "updates.error.invalid": "GitHub zwrócił nieoczekiwaną odpowiedź.",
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
        "settings.autostart.box": "Uruchom RDG Checker po zalogowaniu",
        "settings.autostart.unsupported": "Nieobsługiwane w tym systemie",
        "settings.updates": "Aktualizacje:",
        "settings.updates.box": "Informuj o nowych wersjach RDG Checker",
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
