"""RDG Checker - notifies about new decisions in the register of decisions of GIF (rdg.ezdrowie.gov.pl)."""

# The one place of the version: pyproject.toml reads it from here, the About window shows it.
__version__ = "2.5.0"

# The name the user sees (window titles, tray, notifications, autostart entry). Until 2.4.0 the
# program was called "Check_GIF"; that name stays only where changing it would lose something
# (the config directory, see check_gif.paths) and in code (the package, CHECK_GIF_* variables).
APP_NAME = "RDG Checker"

# The project on GitHub: source code, issues and the releases the update check looks at.
REPOSITORY_OWNER = "olekstomek"
REPOSITORY_NAME = "Scraping-information-from-GIF-website"
REPOSITORY_URL = f"https://github.com/{REPOSITORY_OWNER}/{REPOSITORY_NAME}"
