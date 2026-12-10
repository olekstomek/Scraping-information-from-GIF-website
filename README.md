# Scraping-information-from-GIF-website
The program checks messages on the GIF website (Main Pharmaceutical Inspectorate) and informs about new messages.

You can simple run app via e.g. double click). Download it from [releases](https://github.com/olekstomek/Scraping-information-from-GIF-website/releases) 

Program written in Python (3.15+) using tkinter. To run it from source:

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python script.py
```

On Linux tkinter may have to be installed separately (e.g. `sudo apt install python3-tk`).

The program's task is to automatically check whether new decisions on pharmaceutical products appeared on the website of the Main Pharmaceutical Inspectorate (https://rdg.rejestrymedyczne.csioz.gov.pl/). 
Old page: https://archiwum.gif.gov.pl/pl/decyzje-i-komunikaty/decyzje/decyzje

![](gif_pharmacy.gif)

In the main window:
- if you see the message "No new messages" it means that currently no new information was found on the site,
- if you see "Check failed" the page could not be downloaded or its layout changed (details are shown after a manual check),
- if you see "N new messages on GIF website!" this means that new information has been found on the page, the program will also suggest opening a web page containing detailed information in the default operating system browser. During automatic checking the dialog is shown at most once a day, because displaying it after each automatic check would be cumbersome. The message will always appear when checking manually.

In the program window you can also see when the last message check took place (applies to manual as well as automatic). You can perform a manual check by clicking the "Check new communicates" button. At the bottom of the window you can see the countdown to be automatically checked in seconds and also in minutes. If you turn off automatic checking, a message will appear in the program window: "Automatic checking disabled" (the time will count down in the background but no automatic checking will be performed). Saving the settings does not reset the countdown of the current time (even if a new time value has been set) - the new time will be counted down after checking the information automatically or after checking the information manually.

In the settings you can:
- you can enable or disable automatic checking of information on the website,
- you can set how often automatic checking of new messages should take place - minimum every 300 seconds (5 minutes) and maximum every 3600 seconds (one hour),
- you can set whether after the manual check (by clicking the "Check new communicates" button) the countdown to the next automatic check is to reset or whether the countdown should continue,
- you can set whether the program should ask you before closing the program (option to avoid accidental closing of the program)

The program saves the settings in a text file. If the file does not exist, the program will automatically create a file with default settings (Automatic checking: Yes, Frequency of checking: 600 seconds, After checking manually: New time, Confirm exit from application: Yes). You can always choose the button in the settings that will restore the default settings (the same values as above, they are applied after clicking "Save settings"). If you enter a value other than the number in the check frequency field (e.g. text string), the program will automatically take the value of 300 seconds. If you set the check time above 3600 seconds, the value 3600 will be set, the same if the time is set below 300 seconds - then the value will be set to a minimum value of 300 seconds. If it turns out that the settings file is corrupted (e.g. some parameters are missing), the program replaces it with the default settings. The settings file is stored next to the program (`.exe` or `script.py`), not in the current working directory. If the app is installed with `pip install .` and started with the `check-gif` command, the settings go to the user's config directory instead (`%APPDATA%\check_gif\settings` on Windows, `~/.config/check_gif/settings` elsewhere).

![GIF](https://user-images.githubusercontent.com/26818304/63369461-4b6a5200-c380-11e9-8b4b-33b9a295f91e.png)

## Development

```bash
pip install -r requirements-dev.txt
python -m pytest          # GUI tests are skipped without a display; on headless Linux: xvfb-run -a python -m pytest
ruff check . && ruff format --check .
```

The tests never touch the real GIF website. `tests/fake_gif_server.py` serves the HTML pages from
`tests/fixtures/` (a table imitating the GIF decision register, plus broken layouts and HTTP errors)
on `127.0.0.1`, and any other network connection fails the test.

You can also run the application against the test page by hand:

```bash
python -m tests.fake_gif_server --port 8000
CHECK_GIF_URL=http://127.0.0.1:8000/gif_decisions.html python script.py   # Windows: set CHECK_GIF_URL=... first
```

Code layout:

- `check_gif/scraper.py` - downloading the page and reading dates from the table (no GUI),
- `check_gif/settings.py` - reading, validating and saving the settings file,
- `check_gif/logic.py` - countdown and "when to show the dialog" rules,
- `check_gif/app.py` - the tkinter window; `script.py` is the entry point.
- `check_gif/resources/` - icons (package data). When building an executable with PyInstaller, bundle them with
  `--add-data check_gif/resources:check_gif/resources` (on Windows use `;` instead of `:`).
