# RDG Checker
**RDG Checker - Rejestr Decyzji Głównego Inspektoratu Farmaceutycznego** (Register of Decisions of the Chief Pharmaceutical Inspectorate): the program watches the register of decisions of GIF (https://rdg.ezdrowie.gov.pl/) and informs about new decisions.

Until version 2.4.0 the program was called Check_GIF. Updating keeps your settings and the list of decisions already reported (see "Renamed from Check_GIF" below).

You can simple run app via e.g. double click). Download it from [releases](https://github.com/olekstomek/Scraping-information-from-GIF-website/releases) 

Program written in Python (3.14+) using tkinter. To run it from source:

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python script.py
```

On Linux tkinter may have to be installed separately (e.g. `sudo apt install python3-tk`).

The program's task is to automatically check whether new decisions on pharmaceutical products (withdrawals, suspensions, bans on placing on the market...) appeared in the register of decisions of the Chief Pharmaceutical Inspectorate (https://rdg.ezdrowie.gov.pl/).
It does not read the web page itself: it downloads the register's XML export (https://rdg.ezdrowie.gov.pl/Decision/DownloadPublicXml, the "download XML" button on that page), which has named fields and a unique id for every decision, so a change in the look of the page does not break it.
Old pages: https://rdg.rejestrymedyczne.csioz.gov.pl/, https://archiwum.gif.gov.pl/pl/decyzje-i-komunikaty/decyzje/decyzje

![](gif_pharmacy.gif)

The windows use the Sun Valley theme ([sv-ttk](https://github.com/rdbende/Sun-Valley-ttk-theme), the look of Windows 11), light or dark: by default the same as your system (Windows "app mode"; on Linux the desktop's colour scheme as GNOME, KDE and other desktops give it through the desktop portal, or GNOME's settings), and a change of the system setting is followed while the program runs; you can also choose it in the settings.

The main window lists the newest decisions of the register (the last 30 of the kinds you are notified about): date, kind of decision, product and number. The kind is coloured: withdrawal (Wycofanie z obrotu) and ban (Zakaz wprowadzania) red, suspension (Wstrzymanie w obrocie) orange, re-approval (Ponowne dopuszczenie do obrotu) green, suspension of advertising (Wstrzymanie reklam) grey. Decisions found since the program started are in bold. Select one and click "Download decision" ("Pobierz decyzję"), or double-click it, to download it; "Open register" ("Otwórz rejestr") opens the register page.

**Tray icon and notifications.** The program puts its icon in the system tray (the notification area next to the clock). When new decisions are found:
- it shows a desktop notification (a Windows toast, also kept in the Action Center; a notification of the desktop on Linux) with the decisions and the buttons "Download decision" ("Pobierz decyzję", when there is one decision) or "Show list" ("Pokaż listę", when there are more) and "Open register" ("Otwórz rejestr"); clicking the notification opens the "New messages in GIF" window described below. If the notification cannot be shown (no notification service on Linux, notifications of the program switched off in the Windows settings), that window opens right away instead,
- the tray icon gets a red dot and the window title the number of new decisions, until you open the window or the list (not when you are looking at the main window when they are found).

Closing the main window with its close button only hides it in the tray: the program keeps checking. Click the tray icon to open it again; right-click it for a menu (show the window, check now, settings, exit). To quit, use "Exit" ("Zakończ") in that menu or in "Options". When the program starts with the system (see the settings), it starts in the tray without opening its window.

Where there is no tray (GNOME without an extension such as "AppIndicator and KStatusNotifierItem Support", or Tk older than 9.0) or notifications cannot be shown, the program works as before: the close button quits it (after the question, if it is switched on) and new decisions open the "New messages in GIF" window. If it was started in the tray but no tray takes the icon within a few seconds, the window is shown. The tray icon is Tk's own (`tk systray`, Tk 9.0+, the version in the python.org installers of Python 3.14); the notifications use [desktop-notifier](https://github.com/samschott/desktop-notifier). On Linux whether the notification shows its buttons depends on the desktop.

In the main window:
- if you see the message "No new messages" it means that currently no new information was found on the site,
- if you see "Check failed" the register could not be downloaded or is not the expected XML file (details are shown after a manual check),
- if you see "N new messages on GIF website!" (in Polish: "N nowych komunikatów na stronie GIF!") this means that new decisions have been found, the program also opens the "New messages in GIF" ("Nowe komunikaty GIF") window that lists them. Next to every decision there is a "Download decision" ("Pobierz decyzję") button: it opens the decision's download link from the register (`https://rdg.ezdrowie.gov.pl/pobierz-decyzje/...`) in the default operating system browser, which downloads or shows the document. The "Open register page" ("Otwórz stronę rejestru") button opens the register page (https://rdg.ezdrowie.gov.pl/). The window stays open, so you can download several decisions one after another; if a later check finds more decisions while it is open, they are added at the top. For safety only `https://` links to `rdg.ezdrowie.gov.pl` are opened; a decision with any other link has the button disabled.

"New" means "not reported to you yet". Every decision in the register has a unique id (the one in its "download decision" link; the decision number itself is not unique, GIF sometimes publishes one decision as two entries with the same number). The program remembers the ids of all decisions it has already seen in the file `last_seen.json` (about 30 KB, growing by a few KB a year; ids are never forgotten, so a decision that briefly disappears from the file is not reported again when it comes back), so:
- decisions published while your computer was off (e.g. over the weekend) are reported at the next start,
- a decision published later the same day (e.g. a third one at 14:00 after two at 9:00) is reported too, and so is one added to the register later with an earlier date,
- the window shows each new decision once, both during automatic and manual checks, and it does not come back every few minutes for the same ones. After it has been shown, the main window says "No new messages" again until something newer is published.

On the very first run (no `last_seen.json` yet) the decisions dated today count as new. A `last_seen.json` left by version 2.1 (which read the HTML page and stored the newest date and a count) is migrated: the first check reports what is newer than it, and the file is then saved in the new format. That marker counted the rows of the HTML page, which may not match the entries of the XML file one to one (a decision published as two entries), so on that first check one decision of the last reported day may be reported again or skipped.

If GIF ever changes the links so that less than half of the register matches the remembered ids, the program does not report the whole register: it logs a warning, treats that check like the first run (only decisions dated today are new) and remembers the new ids.

The register file (about 1 MB) is downloaded with the `If-None-Match` / `If-Modified-Since` headers of the previous download, so if the server supports them and nothing changed, it answers "304 Not Modified" and nothing is downloaded again.

The window lists every new decision, newest first: the products, then the kind of decision, its number and the marketing authorisation holder, and a counter saying which decision of that day it is, e.g.:

```
• Slow-Mag B6 535 mg + 5 mg, Tabletki dojelitowe
   Wycofanie z obrotu, Zakaz wprowadzania · 71/WC/ZW/2026 · ETHIFARM Sp. z o.o. Spółka Komandytowa
   (2/2 today, found at 18:09)

• Krople żołądkowe z papaweryną (Fortestomachicae), Krople doustne
   Wycofanie z obrotu · 70/WC/ZW/2026 · ...
   (1/2 today, found at 18:09)
```

A decision with several reasons for the same product (above: withdrawal and a ban on placing on the market) is one item. `(2/2 today, found at 18:09)` means "the 2nd of the 2 decisions dated today, found by the check at 18:09" (the time the program downloaded the register, in your computer's time zone); decisions from earlier days show `yesterday` or the date instead of `today`. The order within a day is the order of the register file. At most 200 decisions are listed ("… and N more" below them); the list scrolls.

In the program window you can also see when the last message check took place (applies to manual as well as automatic). You can perform a manual check by clicking the "Check new communicates" ("Sprawdź nowe komunikaty") button. At the bottom of the window you can see the countdown to be automatically checked in seconds and also in minutes. If you turn off automatic checking, a message will appear in the program window: "Automatic checking disabled" ("Automatyczne sprawdzanie wyłączone") (the time will count down in the background but no automatic checking will be performed). Saving the settings does not reset the countdown of the current time (even if a new time value has been set) - the new time will be counted down after checking the information automatically or after checking the information manually.

The program is in Polish by default; this README names the English texts, with the Polish ones in brackets where it helps to find them. The settings are in the menu "Options" > "Settings" ("Opcje" > "Ustawienia").

The menu "Help" ("Pomoc") has:
- "How to use the program" ("Jak korzystać z programu", also F1): a window that describes the program - where the data comes from, checking (every 30 minutes by default), the list and downloading, notifications, the tray icon, the kinds of decision, the settings, autostart and the folder with the program's files,
- "Report a problem…" ("Zgłoś problem…"): opens the project's [issues on GitHub](https://github.com/olekstomek/Scraping-information-from-GIF-website/issues) in the browser,
- "Check for updates…" ("Sprawdź aktualizacje…"): asks GitHub right away whether a newer version has been released and always answers (you have the newest version / a new version is available, with a question whether to open its page / no version released yet / the check failed); see "New versions" below,
- "About RDG Checker" ("O programie"): version, features, licence, link to the source code and the versions of Python, Tk and the system (worth adding to a bug report).

In the settings you can:
- you can choose the look of the program ("Wygląd" / "Appearance"): "As in the system" ("Jak w systemie", the default), "Light" ("Jasny") or "Dark" ("Ciemny"). It is applied as soon as you save the settings,
- you can choose the language of the program ("Język" / "Language"): Polski (the default) or English. The change is applied as soon as you click "Save settings" ("Zapisz ustawienia"): the main window and an open window of new decisions switch to the new language right away, no restart needed. The names of the kinds of decision are always shown as the register gives them (in Polish),
- you can enable or disable automatic checking of information on the website,
- you can set how often automatic checking of new messages should take place - minimum every 300 seconds (5 minutes) and maximum every 3600 seconds (one hour),
- you can set whether after the manual check (by clicking the "Check new communicates" button) the countdown to the next automatic check is to reset or whether the countdown should continue,
- you can set whether the program should ask you before closing the program (option to avoid accidental closing of the program)
- you can choose which kinds of decision you want to be notified about ("Notify about decisions" / "Powiadamiaj o decyzjach"): Wycofanie z obrotu, Wstrzymanie w obrocie, Zakaz wprowadzania, Ponowne dopuszczenie do obrotu, Wstrzymanie reklam (the `<PrzyczynaNazwa>` values of the XML file, the same as the "Rodzaj decyzji" list on the register page). By default all are ticked; at least one must stay ticked. A decision with several kinds (e.g. withdrawal and a ban) is reported if any of them is ticked. While any kind is unticked, a warning at the bottom of the main window says that the messages are filtered and lists the kinds that are reported. Decisions of unticked kinds are not shown or counted (also not in the "(2/3 today)" counter, which counts only the decisions of the ticked kinds), but they are still remembered as seen, so ticking a kind again later does not bring back old decisions of that kind. A kind GIF adds in the future (not in the list above) is always reported. The XML file has no information about the area (region) a decision applies to, so it cannot be filtered by area.
- you can switch off the check for new versions of the program ("Updates" / "Aktualizacje", on by default; see "New versions" below),
- you can set whether the program should start when you log in ("Start with the system" / "Uruchamiaj razem z systemem"). The entry starts the program with `--minimized`, i.e. in the tray (an entry made by an older version, without it, still counts as on and is updated at the next start). On Windows this adds the value `RDG Checker` to `HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Run` (no administrator rights needed, it is visible in Task Manager > Startup apps); on Linux it creates `~/.config/autostart/rdg-checker.desktop` (GNOME, KDE, XFCE and other XDG desktops). The checkbox always shows the real state of the system: if you remove the entry by hand or disable it (Task Manager > Startup apps on Windows, the desktop's startup settings on Linux), the option is shown as off, and ticking it again turns the entry back on. It is not stored in `settings.json`. On other systems (e.g. macOS) the option is disabled. The entry starts the same copy of the program that turned it on (the `.exe`, `script.py` with the same Python - also the one of a virtual environment - or `python -m check_gif` after `pip install`). After moving the program the option is shown as off, because the entry still starts the old copy; tick it and save to point it at the new place.

The program saves the settings in the file `settings.json` in your user config directory: `%APPDATA%\Check_GIF` on Windows, `~/.config/Check_GIF` on Linux (or `$XDG_CONFIG_HOME/Check_GIF`), `~/Library/Application Support/Check_GIF` on macOS (the directory keeps the program's old name, see below). `last_seen.json` and `updates.json` (the newest version you have been told about) are kept in the same directory. Both files are written atomically (to a temporary file first, then swapped in), so a crash or power loss while saving never leaves a half-written file. If the file does not exist, the program will automatically create a file with default settings (Automatic checking: Yes, Frequency of checking: 1800 seconds (30 minutes), After checking manually: New time, Confirm exit from application: Yes, Notify about decisions: all kinds, Language: Polski, Appearance: as in the system, Updates: on). You can always choose the button in the settings that will restore the default settings (the same values as above, they are applied after clicking "Save settings"). If you enter a value other than a whole number in the check frequency field (e.g. a text string), the program will warn you and take the value of 300 seconds. If you set the check time above 3600 seconds, the value 3600 will be set, the same if the time is set below 300 seconds - then the value will be set to a minimum value of 300 seconds. If it turns out that the settings file is corrupted (e.g. invalid JSON or a value of the wrong type), the program replaces it with the default settings; a missing single option just takes its default value.

The file has a `version` field, so future versions of the program can migrate it. Settings from versions before 2.1 (a four-line text file `settings` next to the `.exe` or `script.py`, or in `~/.config/check_gif/` / `%APPDATA%\check_gif\` after `pip install`) are migrated automatically on the first start; the old file is left untouched and can be deleted. A `settings.json` of version 1 (before the choice of decision kinds) is read as "notify about all kinds" and saved as version 2 the next time you save the settings. A `settings.json` of version 2 (before the choice of language, when the program was in English only) is read with the language set to Polish, the new default; pick English in the settings to go back. A `settings.json` of version 3 (before the choice of the look) gets "as in the system". A `settings.json` of version 4 (before the update check) gets the update check switched on. An older version of the program started with a file of a newer version uses its default settings and leaves the file alone, but if you click "Save settings" in it, the file is written in its older format and the newer options (the look, the language, the choice of decision kinds) are lost.

Example `settings.json`:

```json
{
  "version": 5,
  "automatic_checking": true,
  "interval_seconds": 1800,
  "reset_timer_after_manual_check": true,
  "confirm_exit": true,
  "ignored_decision_kinds": [
    "Wstrzymanie reklam"
  ],
  "language": "pl",
  "theme": "system",
  "check_for_updates": true
}
```

`ignored_decision_kinds` lists the kinds that are unticked (an empty list = notify about everything). `language` is `"pl"` or `"en"`; an unknown value is read as `"pl"`. `theme` is `"system"`, `"light"` or `"dark"`; an unknown value is read as `"system"`.

![GIF](https://user-images.githubusercontent.com/26818304/63369461-4b6a5200-c380-11e9-8b4b-33b9a295f91e.png)

### New versions

At start and then once a day (while it runs; an hour after a failed attempt, e.g. no network yet) the program asks GitHub for the newest release of this repository
(`https://api.github.com/repos/olekstomek/Scraping-information-from-GIF-website/releases/latest`) and compares its tag
(e.g. `v2.5.0`) with its own version. If the release is newer, it says so once: a desktop notification with the button
"Open release page" ("Otwórz stronę wydania") or, where notifications cannot be shown, a question whether to open that
page (asked when the main window is shown, not while the program is hidden in the tray). The same version is not announced again (also after a restart: the announced version is kept in `updates.json`
next to the settings); a still newer one is. Nothing is downloaded or installed automatically: you download the new
version from the release page.

- No account or token is used and nothing about you is sent, only the header `User-Agent: RDG-Checker/<version>`.
  GitHub allows 60 such requests an hour from one IP address, far more than the program needs.
- Drafts, pre-releases and tags that are not a plain version (`v2.5.0-rc1`, `nightly`) are ignored. A repository
  without releases is "nothing newer", not an error.
- An automatic check that fails (offline, GitHub not reachable) says nothing and is tried again the next day.
- The browser only ever opens this repository's release pages on `https://github.com`; any other link in the answer
  is replaced with the repository's releases page.
- The option "Updates" ("Aktualizacje") in the settings switches the automatic check off (the menu item still works).

**Releasing a version** (for the maintainer): set `__version__` in `check_gif/__init__.py`, merge, then push a tag
`v` + that version, e.g. `git tag v2.5.0 && git push origin v2.5.0`. The workflow `.github/workflows/release.yml`
checks that the tag matches `__version__`, builds the wheel and the source archive and creates the GitHub release
with them and notes generated from the merged pull requests. Attach a Windows `.exe` to the release by hand if you
build one.

### Renamed from Check_GIF

Version 2.4.0 renamed the program from Check_GIF to RDG Checker (window titles, the tray icon, the notifications, the autostart entry). After updating:
- the settings and the list of decisions already reported stay where they were: the config directory keeps its old name `Check_GIF`, so nothing is reported twice and going back to an older version still works,
- an autostart entry made by an older version (the value `Check_GIF` in the Run key on Windows, `~/.config/autostart/check_gif.desktop` on Linux) still counts as on, and at the first start it is replaced with the entry under the new name (`RDG Checker`, `rdg-checker.desktop`). An old entry switched off in Task Manager or the desktop's settings is left alone; ticking the option in the settings replaces it,
- on Windows the notifications come from "RDG Checker", which Windows treats as a new sender: if you had changed the notification settings of Check_GIF (Settings > System > Notifications), set them again for RDG Checker,
- `pip install` also gives the command `rdg-checker` (`check-gif` still works); the Python package stays `check_gif` and the environment variables `CHECK_GIF_*` keep their names.

## Development

```bash
pip install -r requirements-dev.txt
python -m pytest          # GUI tests are skipped without a display; on headless Linux: xvfb-run -a python -m pytest
ruff check . && ruff format --check .
```

`CHECK_GIF_CONFIG_DIR` points the app at another config directory, so a test run does not change your real settings.
The tests always use a temporary one.

The tests never touch the real GIF website. `tests/fake_gif_server.py` serves the files from
`tests/fixtures/` (`register.xml` is a trimmed copy of the real XML export with its quirks, plus broken files, an HTML
maintenance page and HTTP errors; it supports `ETag` / `304 Not Modified`) on `127.0.0.1`, and any other network
connection or DNS lookup fails the test (proxy variables are ignored as well). The update check is tested the same
way against `tests/fake_github_server.py`, which imitates GitHub's "latest release" answer.

Dependencies: `pyproject.toml` declares compatible ranges, `requirements*.txt` pin the exact tested versions, and
`tests/test_dependencies.py` fails if the two drift apart. Dependabot (`.github/dependabot.yml`) proposes updates weekly.

You can also run the application against the test page by hand:

```bash
python -m tests.fake_gif_server --port 8000
CHECK_GIF_URL=http://127.0.0.1:8000/register.xml CHECK_GIF_CONFIG_DIR=/tmp/check_gif python script.py   # Windows: set both variables first
```

and the update check against a pretend newer release:

```bash
python -m tests.fake_github_server --port 8001 --tag v9.0.0
CHECK_GIF_UPDATES_URL=http://127.0.0.1:8001/releases/latest CHECK_GIF_CONFIG_DIR=/tmp/check_gif python script.py
```

Code layout:

- `check_gif/register.py` - downloading and parsing the XML register, deciding which decisions are new (no GUI),
- `check_gif/settings.py` - reading, validating, migrating and saving the settings file,
- `check_gif/state.py` - the "already seen decisions" file (`last_seen.json`),
- `check_gif/paths.py` - where the files live (`platformdirs`),
- `check_gif/updates.py` - asking GitHub for the newest release and comparing versions (`updates.json`),
- `check_gif/autostart.py` - starting with the system (Windows registry, XDG autostart),
- `check_gif/storage.py` - atomic file writes,
- `check_gif/logic.py` - countdown and "when to show the new decisions window" rules, text of its entries and of the notification, which download links are allowed,
- `check_gif/i18n.py` - the texts of the user interface in Polish and English (one dict per language; `tests/test_i18n.py` checks that both have the same keys and placeholders),
- `check_gif/theme.py` - the light / dark theme (sv-ttk, darkdetect) and the colours of the kinds of decision,
- `check_gif/tray.py` - the tray icon with the red dot (Tk's `tk systray`),
- `check_gif/notify.py` - desktop notifications (desktop-notifier, in its own asyncio thread; callbacks come back to Tk's thread),
- `check_gif/app.py` - the tkinter windows; `script.py` is the entry point (`--minimized` starts it in the tray).
- `check_gif/resources/` - icons (package data). When building an executable with PyInstaller, bundle them with
  `--add-data check_gif/resources:check_gif/resources` (on Windows use `;` instead of `:`), and add
  `--collect-data sv_ttk` for the theme's images.
