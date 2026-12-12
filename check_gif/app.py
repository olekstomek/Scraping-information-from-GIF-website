"""Tkinter user interface of RDG Checker.

The main window lists the newest decisions of the register, coloured by their kind, with the ones
found since the program started in bold. New decisions are announced by a desktop notification
(with "Download decision" / "Open register" buttons) and a red dot on the tray icon; where
notifications cannot be shown, the "new decisions" window opens instead, as before.

With a tray icon, closing the main window only hides it: the program keeps checking in the
background and is quit from the tray menu or Options > Exit.
"""

from __future__ import annotations

import logging
import platform
import sys
import threading
import tkinter as tk
import webbrowser
from collections.abc import Callable, Sequence
from concurrent.futures import Future
from datetime import date, datetime
from pathlib import Path
from tkinter import font as tkfont
from tkinter import messagebox, ttk

from check_gif import APP_NAME, REPOSITORY_URL, __version__, autostart, i18n, paths, register, updates
from check_gif.i18n import tr, tr_plural
from check_gif.logic import (
    MAX_LISTED,
    Countdown,
    download_url,
    entry_text,
    filter_warning,
    should_notify,
    status_text,
    toast_text,
)
from check_gif.notify import Toast, Toasts
from check_gif.settings import (
    DEFAULT_INTERVAL_SECONDS,
    MAX_INTERVAL_SECONDS,
    MIN_INTERVAL_SECONDS,
    THEMES,
    Settings,
    load_settings,
    parse_interval,
    save_settings,
)
from check_gif.state import load_seen, save_seen
from check_gif.theme import Theme, kind_tag
from check_gif.tray import Tray

log = logging.getLogger(__name__)

POLL_MS = 100
# After a start in the tray: how long to wait for the tray to take the icon (on Linux it docks
# asynchronously, and there may be no tray at all) before showing the window after all.
DOCK_TIMEOUT_MS = 3000
ISSUES_URL = f"{REPOSITORY_URL}/issues"

TrayFactory = Callable[..., Tray | None]
ToastsFactory = Callable[..., Toasts | None]


def resource_dir() -> Path:
    """Icons are package data, so they are found from a source checkout, after
    ``pip install`` and in a PyInstaller bundle (``--add-data check_gif/resources:check_gif/resources``)."""
    return Path(__file__).resolve().parent / "resources"


def run_in_daemon_thread[T](function: Callable[..., T], *args: object) -> Future[T]:
    """Run ``function`` in a daemon thread and return its Future.

    ThreadPoolExecutor workers are joined at interpreter exit, so closing the
    window during a slow request left the process alive for up to the HTTP
    timeout (~35 s). A daemon thread is simply dropped when the app exits.
    """
    future: Future[T] = Future()

    def worker() -> None:
        if not future.set_running_or_notify_cancel():
            return
        try:
            future.set_result(function(*args))
        except BaseException as exc:
            future.set_exception(exc)

    threading.Thread(target=worker, name="gif-check", daemon=True).start()
    return future


def set_window_icon(window: tk.Misc, icon_name: str) -> None:
    # .ico files are only supported by Tk on Windows; elsewhere keep the default icon.
    try:
        window.iconbitmap(str(resource_dir() / icon_name))
    except tk.TclError:
        log.debug("Icon %s not supported on this platform", icon_name)


def center_window(window: tk.Misc, width: int, height: int) -> None:
    x = (window.winfo_screenwidth() - width) // 2
    y = (window.winfo_screenheight() - height) // 2
    window.geometry(f"{width}x{height}+{x}+{y}")


def accent_button_style(widget: tk.Misc) -> str:
    """The Sun Valley theme's blue button where the theme is in use, the plain one otherwise."""
    return "Accent.TButton" if ttk.Style(widget).theme_use().startswith("sun-valley") else "TButton"


class Fonts:
    """The fonts of the windows: the Sun Valley theme's own (Segoe UI Variable on Windows 11)
    when it is loaded, otherwise ones derived from Tk's default font."""

    def __init__(self, root: tk.Misc) -> None:
        names = set(tkfont.names(root))
        if {"SunValleyBodyStrongFont", "SunValleySubtitleFont"} <= names:
            self.body = "SunValleyBodyFont"
            self.strong = "SunValleyBodyStrongFont"
            self.title = "SunValleySubtitleFont"
            self.caption = "SunValleyCaptionFont"
            return
        default = tkfont.nametofont("TkDefaultFont", root=root)
        size = abs(int(default.cget("size"))) or 10
        self.body = default
        self.strong = default.copy()
        self.strong.configure(weight="bold")
        self.title = default.copy()
        self.title.configure(size=size + 5, weight="bold")
        self.caption = default.copy()
        self.caption.configure(size=max(size - 1, 7))


class CheckGifApp:
    WIDTH = 760
    HEIGHT = 480
    COLUMNS = ("date", "kind", "product", "number")

    def __init__(
        self,
        root: tk.Tk,
        settings_file: Path,
        url: str = register.URL,
        page_url: str = register.PAGE_URL,
        state_file: Path | None = None,
        legacy_settings_files: tuple[Path, ...] = (),
        system_autostart: autostart.Autostart | None = None,
        tray: TrayFactory | None = Tray.create,
        toasts: ToastsFactory | None = Toasts.create,
        start_hidden: bool = False,
        system_dark: Callable[[], bool] | None = None,
        updates_url: str = updates.URL,
        updates_file: Path | None = None,
    ) -> None:
        self.root = root
        # None where the system has no supported autostart (the option is then disabled).
        self.autostart = system_autostart
        self.settings_file = settings_file
        self.state_file = state_file or settings_file.with_name(paths.STATE_FILE)
        self.url = url
        self.page_url = page_url
        self.updates_url = updates_url
        self.updates_file = updates_file or settings_file.with_name(paths.UPDATES_FILE)
        self.settings = load_settings(settings_file, legacy_settings_files)
        i18n.set_language(self.settings.language)
        self.countdown = Countdown(self.settings.interval_seconds)
        self.seen = load_seen(self.state_file)
        # ETag / Last-Modified of the last download, so an unchanged register is not downloaded again.
        # Kept in memory only: after a restart the first check downloads the whole file.
        self.validators: register.Validators | None = None
        self.settings_window: SettingsWindow | None = None
        self.new_decisions_window: NewDecisionsWindow | None = None
        self.help_window: HelpWindow | None = None
        self.about_window: AboutWindow | None = None
        self._pending: Future[register.CheckResult] | None = None
        # What the status line shows, kept so it can be shown again in another language:
        # None = nothing checked yet, a CheckResult, or an exception of the failed check.
        self._last_outcome: register.CheckResult | Exception | None = None
        self._last_check_time: datetime | None = None
        # Every decision of the last download, and the newest wanted ones listed in the main window.
        self.decisions: tuple[register.Decision, ...] = ()
        self.recent: tuple[register.Decision, ...] = ()
        # Keys of the decisions reported since the program started (shown in bold) and of those
        # the user has not looked at yet (the red dot on the tray icon).
        self.new_keys: set[str] = set()
        self.unread_keys: set[str] = set()
        self._told_about_tray = False
        # Update check: the newest version already announced (announced once), when GitHub was
        # last asked (None = not yet), how long until it is asked again (a day, an hour after a
        # failure), the running request, whether the user asked for it, and a question about a
        # new version kept until the main window is shown.
        self.notified_version = updates.load_notified_version(self.updates_file)
        self._last_update_check: datetime | None = None
        self._update_interval_seconds = updates.CHECK_INTERVAL_SECONDS
        self._update_question: tuple[updates.Release, str] | None = None
        self._update_pending: Future[updates.UpdateCheck] | None = None
        self._update_manual = False

        theme_options = {"system_dark": system_dark} if system_dark is not None else {}
        self.theme = Theme(root, self._on_theme_changed, **theme_options)
        # Before any widget, so they are created with the theme's look and fonts.
        self.theme.apply(self.settings.theme)
        self.fonts = Fonts(root)

        root.title(APP_NAME)
        center_window(root, self.WIDTH, self.HEIGHT)
        root.minsize(560, 360)
        set_window_icon(root, "main.ico")
        root.protocol("WM_DELETE_WINDOW", self.close_window)
        root.bind("<FocusIn>", lambda _event: self._mark_read_if_visible(), add="+")
        self.bind_help_key(root)

        self._build_main_window()
        self._on_theme_changed(self.theme.mode or "light")

        # The tray icon and the notifications are optional: without them the program behaves as
        # before (the window stays open, new decisions open their own window).
        self.tray = (
            tray(root, resource_dir() / "tray.png", tr("tray.tooltip"), self.show_window, self._tray_menu)
            if tray
            else None
        )
        self.toasts = toasts(root, resource_dir() / "main.ico") if toasts else None
        self._update_texts()

        if self.autostart is not None:
            try:
                self.autostart.upgrade()
            except OSError as exc:
                log.warning("Cannot update the autostart entry: %s", exc)
        if start_hidden and self.tray is not None:
            root.withdraw()
            root.after(DOCK_TIMEOUT_MS, self._show_window_if_no_tray)

        self.root.after(1000, self._tick)
        self.start_check(manual=False)
        if self.settings.check_for_updates:
            self.start_update_check(manual=False)

    # --- main window --------------------------------------------------------
    def _build_main_window(self) -> None:
        root = self.root
        self.frame = ttk.Frame(root, padding=(16, 12))
        self.frame.pack(fill=tk.BOTH, expand=True)

        header = ttk.Frame(self.frame)
        header.pack(fill=tk.X)
        self.check_icon = tk.PhotoImage(master=root, file=str(resource_dir() / "check_icon.png"))
        self.check_button = ttk.Button(
            header, image=self.check_icon, compound="left", command=self.manual_check, style=accent_button_style(root)
        )
        self.check_button.pack(side=tk.RIGHT, anchor=tk.N)
        self.status_label = ttk.Label(header, font=self.fonts.title)
        self.status_label.pack(anchor=tk.W)
        self.last_check_label = ttk.Label(header, font=self.fonts.caption)
        self.last_check_label.pack(anchor=tk.W, pady=(2, 0))

        # Bottom first, so the list gets whatever height is left.
        self.countdown_label = ttk.Label(self.frame, font=self.fonts.caption)
        self.countdown_label.pack(side=tk.BOTTOM, anchor=tk.W, pady=(6, 0))
        # Shown only while some kinds of decision are switched off (packed above the countdown).
        self.filter_label = ttk.Label(self.frame, justify=tk.LEFT, wraplength=self.WIDTH - 40, font=self.fonts.caption)
        actions = ttk.Frame(self.frame)
        actions.pack(side=tk.BOTTOM, fill=tk.X, pady=(8, 0))
        self.download_button = ttk.Button(actions, command=self.download_selected, state=tk.DISABLED)
        self.download_button.pack(side=tk.LEFT)
        self.open_page_button = ttk.Button(actions, command=self.open_register_page)
        self.open_page_button.pack(side=tk.LEFT, padx=(8, 0))

        self.list_header = ttk.Label(self.frame, font=self.fonts.strong)
        self.list_header.pack(anchor=tk.W, pady=(14, 6))
        body = ttk.Frame(self.frame)
        body.pack(fill=tk.BOTH, expand=True)
        self.tree = ttk.Treeview(body, columns=self.COLUMNS, show="headings", selectmode="browse", height=8)
        widths = {"date": 90, "kind": 190, "product": 330, "number": 120}
        for column in self.COLUMNS:
            self.tree.column(column, width=widths[column], stretch=column == "product", anchor=tk.W)
        scrollbar = ttk.Scrollbar(body, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.tree.bind("<<TreeviewSelect>>", lambda _event: self._update_download_button())
        self.tree.bind("<Double-1>", lambda _event: self.download_selected())
        self.tree.bind("<Return>", lambda _event: self.download_selected())
        # Shown over the list until the first successful check.
        self.empty_label = ttk.Label(body, font=self.fonts.caption)

    def _update_list(self) -> None:
        selected = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        for decision in self.recent:
            tags = []
            if (kind := kind_tag(decision.kinds)) is not None:
                tags.append(f"kind:{kind}")
            if decision.key in self.new_keys:
                tags.append("new")
            self.tree.insert(
                "",
                tk.END,
                iid=decision.key,
                values=(
                    decision.issued.isoformat(),
                    ", ".join(decision.kinds),
                    decision.title or tr("decisions.no_product_name"),
                    decision.number,
                ),
                tags=tags,
            )
        if keep := [key for key in selected if self.tree.exists(key)]:
            self.tree.selection_set(keep)
        if self.recent:
            self.empty_label.place_forget()
        else:
            self.empty_label.place(relx=0.5, rely=0.5, anchor=tk.CENTER)
        self._update_download_button()

    def selected_decision(self) -> register.Decision | None:
        selection = self.tree.selection()
        if not selection:
            return None
        return next((d for d in self.recent if d.key == selection[0]), None)

    def _update_download_button(self) -> None:
        decision = self.selected_decision()
        enabled = decision is not None and download_url(decision) is not None
        self.download_button.config(state=tk.NORMAL if enabled else tk.DISABLED)

    def download_selected(self) -> None:
        decision = self.selected_decision()
        if decision is not None and (url := download_url(decision)):
            webbrowser.open(url)

    def _on_theme_changed(self, mode: str) -> None:
        """Colours of the theme's light or dark mode for what has colours of its own."""
        if not hasattr(self, "tree"):
            return  # called by the first apply, before the widgets exist
        for kind in register.DECISION_KINDS:
            self.tree.tag_configure(f"kind:{kind}", foreground=self.theme.kind_colour(kind))
        self.tree.tag_configure("new", font=self.fonts.strong)
        # Titles of the settings' sections; per theme, so set again after every switch.
        ttk.Style(self.root).configure("TLabelframe.Label", font=self.fonts.strong)
        self.filter_label.config(foreground=self.theme.status_colour("warning"))
        self._update_status_label()
        self._update_countdown_label()
        for window in (self.new_decisions_window, self.help_window):
            if window is not None and window.window.winfo_exists():
                window.update_colours()

    # --- texts ------------------------------------------------------------
    def _update_texts(self) -> None:
        """(Re)write every text of the main window in the current language."""
        self.root.config(menu=self._create_menu())
        self.check_button.config(text=tr("button.check"))
        self.list_header.config(text=tr("list.header"))
        for column in self.COLUMNS:
            self.tree.heading(column, text=tr(f"list.{column}"))
        self.empty_label.config(text=tr("list.empty"))
        self.download_button.config(text=tr("list.download"))
        self.open_page_button.config(text=tr("list.open_page"))
        self._update_list()
        self._update_status_label()
        self._update_last_check_label()
        self._update_countdown_label()
        self._update_filter_label()
        self._update_unread()

    def _update_status_label(self) -> None:
        outcome = self._last_outcome
        if isinstance(outcome, Exception):
            self.status_label.config(text=tr("status.failed"), foreground=self.theme.status_colour("error"))
        elif outcome is None:
            self.status_label.config(text=tr("status.none"), foreground="")
        else:
            self.status_label.config(text=status_text(outcome), foreground="")

    def _update_last_check_label(self) -> None:
        when = self._last_check_time
        text = f"{when:%Y-%m-%d %H:%M:%S}" if when is not None else tr("last_check.never")
        self.last_check_label.config(text=tr("last_check", time=text))

    # --- menu -------------------------------------------------------------
    def _create_menu(self) -> tk.Menu:
        # Rebuilt on every change of language: destroy the old one, or its widgets stay in Tk.
        old = self.root.cget("menu")
        if old:
            self.root.nametowidget(old).destroy()
        menubar = tk.Menu(self.root)
        options = tk.Menu(menubar, tearoff=0)
        options.add_command(label=tr("menu.settings"), command=self.open_settings)
        options.add_separator()
        options.add_command(label=tr("menu.exit"), command=self.confirm_quit)
        menubar.add_cascade(label=tr("menu.options"), menu=options)
        help_menu = tk.Menu(menubar, tearoff=0)
        help_menu.add_command(label=tr("menu.help.guide"), command=self.show_help, accelerator="F1")
        help_menu.add_command(label=tr("menu.report"), command=self.report_problem)
        help_menu.add_command(label=tr("menu.updates"), command=self.check_for_updates)
        help_menu.add_separator()
        help_menu.add_command(label=tr("menu.about"), command=self.about)
        menubar.add_cascade(label=tr("menu.help"), menu=help_menu)
        return menubar

    def _tray_menu(self) -> tk.Menu:
        """The menu of the tray icon, built when it is opened (so it is in the current language)."""
        old = getattr(self, "_tray_menu_widget", None)
        if old is not None and old.winfo_exists():
            old.destroy()
        menu = self._tray_menu_widget = tk.Menu(self.root, tearoff=0)
        menu.add_command(label=tr("tray.show"), command=self.show_window)
        menu.add_command(label=tr("tray.check"), command=self.manual_check)
        menu.add_command(label=tr("menu.settings"), command=self.open_settings)
        menu.add_separator()
        menu.add_command(label=tr("menu.exit"), command=self.confirm_quit)
        return menu

    def about(self) -> None:
        if self.about_window is not None and self.about_window.window.winfo_exists():
            self.about_window.show()
            return
        self.about_window = AboutWindow(self)

    def show_help(self) -> None:
        if self.help_window is not None and self.help_window.window.winfo_exists():
            self.help_window.show()
            return
        self.help_window = HelpWindow(self)

    def bind_help_key(self, window: tk.Misc) -> None:
        """F1 opens the help from ``window`` (each window of the program, not only the main one)."""
        window.bind("<F1>", lambda _event: self.show_help())

    def open_url(self, url: str, parent: tk.Misc | None = None) -> None:
        """Open ``url`` in the browser. Where no browser can be opened, copy it to the clipboard
        and show it, so the user is not left with a click that silently did nothing."""
        try:
            opened = webbrowser.open(url)
        except webbrowser.Error:
            opened = False
        if opened:
            return
        log.warning("Cannot open a browser for %s", url)
        self.root.clipboard_clear()
        self.root.clipboard_append(url)
        messagebox.showinfo(tr("browser.failed.title"), tr("browser.failed.text", url=url), parent=parent or self.root)

    def report_problem(self, parent: tk.Misc | None = None) -> None:
        """Open the project's GitHub issues in the browser, where a problem can be reported."""
        self.open_url(ISSUES_URL, parent)

    def open_settings(self) -> None:
        if self.settings_window is not None and self.settings_window.window.winfo_exists():
            self.settings_window.window.lift()
            return
        self.settings_window = SettingsWindow(self)

    def apply_settings(self, settings: Settings) -> None:
        # Save first: if it fails (OSError), the running app must keep the old settings,
        # because the user is told that nothing was saved.
        save_settings(self.settings_file, settings)
        language_changed = settings.language != self.settings.language
        theme_changed = settings.theme != self.settings.theme
        kinds_changed = settings.ignored_decision_kinds != self.settings.ignored_decision_kinds
        self.settings = settings
        self.countdown.interval = settings.interval_seconds
        if theme_changed:
            self.theme.apply(settings.theme)
        if kinds_changed:
            # The list shows the kinds wanted now, without waiting for the next check.
            self._refresh_list()
        if language_changed:
            # The new language is used right away: the main window and an open list of new
            # decisions are rewritten (the settings window closes after saving anyway).
            i18n.set_language(settings.language)
            self._update_texts()
            for window in (self.new_decisions_window, self.help_window, self.about_window):
                if window is not None and window.window.winfo_exists():
                    window.update_texts()
        else:
            self._update_countdown_label()
            self._update_filter_label()

    def _update_filter_label(self) -> None:
        text = filter_warning(self.settings.ignored_decision_kinds)
        if text:
            self.filter_label.config(text=text)
            self.filter_label.pack(side=tk.BOTTOM, fill=tk.X, pady=(8, 0), before=self.countdown_label)
        else:
            self.filter_label.pack_forget()

    # --- window, tray and quitting ----------------------------------------
    def tray_is_shown(self) -> bool:
        return self.tray is not None and self.tray.is_shown()

    def close_window(self) -> None:
        """The window's close button: into the tray if there is one, otherwise quit."""
        if not self.tray_is_shown():
            self.confirm_quit()
            return
        self.root.withdraw()
        if not self._told_about_tray and self.toasts is not None:
            self._told_about_tray = True
            hint = Toast(tr("toast.hidden.title"), tr("toast.hidden"), on_clicked=self.show_window)
            self.toasts.send(hint, on_failed=lambda _exc: None)

    def show_window(self) -> None:
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()
        self._mark_read()

    def _show_window_if_no_tray(self) -> None:
        # Started in the tray, but no tray took the icon: the user could not open the window.
        if not self.tray_is_shown() and self.root.winfo_exists():
            log.info("The tray icon is not shown (no system tray?), showing the window")
            self.show_window()

    def confirm_quit(self) -> None:
        if not self.settings.confirm_exit or messagebox.askokcancel(
            tr("quit.title"), tr("quit.text"), parent=self.root
        ):
            self.shutdown()

    def shutdown(self) -> None:
        self.theme.stop()
        if self.tray is not None:
            self.tray.destroy()
            self.tray = None
        if self.toasts is not None:
            self.toasts.close()
            self.toasts = None
        self.root.destroy()

    # --- unread decisions (tray dot) ---------------------------------------
    def main_window_in_view(self) -> bool:
        """Whether the main window is shown and has the keyboard focus (the user is at it)."""
        try:
            if self.root.state() != "normal":
                return False
            focus = self.root.focus_displayof()
        except tk.TclError, KeyError:  # KeyError: focus in a window Tkinter did not create
            return False
        return focus is not None and focus.winfo_toplevel() == self.root

    def _mark_read_if_visible(self) -> None:
        if self.root.winfo_exists() and self.root.state() == "normal":
            self._mark_read()

    def _mark_read(self) -> None:
        if self.unread_keys:
            self.unread_keys.clear()
            self._update_unread()
        # The hidden list prepared for a notification holds only what the user has not seen yet:
        # once they have looked, the next notification starts a new one.
        window = self.new_decisions_window
        if window is not None and not window.shown and window.window.winfo_exists():
            window.close()
            self.new_decisions_window = None

    def _update_unread(self) -> None:
        count = len(self.unread_keys)
        self.root.title(f"{APP_NAME} ({count})" if count else APP_NAME)
        if self.tray is not None:
            self.tray.set_badge(count > 0)
            self.tray.set_tooltip(tr_plural("tray.tooltip.new", count) if count else tr("tray.tooltip"))

    # --- countdown --------------------------------------------------------
    def _tick(self) -> None:
        if self.countdown.tick() and self.settings.automatic_checking:
            self.start_check(manual=False)
        self._update_countdown_label()
        if self.settings.check_for_updates and self._update_check_due():
            self.start_update_check(manual=False)
        self._ask_postponed_update_question()
        self.root.after(1000, self._tick)

    def _update_countdown_label(self) -> None:
        if not self.settings.automatic_checking:
            self.countdown_label.config(text=tr("countdown.disabled"), foreground=self.theme.status_colour("error"))
        elif self._pending is not None:
            self.countdown_label.config(text=tr("countdown.checking"), foreground=self.theme.status_colour("busy"))
        else:
            seconds = self.countdown.remaining
            self.countdown_label.config(
                text=tr("countdown.remaining", seconds=seconds, minutes=i18n.format_decimal(seconds / 60)),
                foreground=self.theme.status_colour("ok"),
            )

    # --- checking ---------------------------------------------------------
    @staticmethod
    def _check(
        today: date,
        url: str,
        seen: register.Seen | register.LastSeen | None,
        validators: register.Validators | None,
        ignored_kinds: tuple[str, ...] = (),
    ) -> register.CheckResult:
        # Looked up at call time, so tests can replace register.check_for_new_messages.
        # Decisions of the kinds switched off in the settings are neither shown nor counted,
        # but they are remembered as seen like the rest (see register.summarize).
        return register.check_for_new_messages(today, url, seen, validators=validators, ignored_kinds=ignored_kinds)

    def manual_check(self) -> None:
        if self.settings.reset_timer_after_manual_check:
            self.countdown.reset()
        self.start_check(manual=True)

    def start_check(self, *, manual: bool) -> None:
        """Run the HTTP request in a worker thread so the window never freezes."""
        if self._pending is not None:
            return
        self._pending = run_in_daemon_thread(
            self._check, date.today(), self.url, self.seen, self.validators, self.settings.ignored_decision_kinds
        )
        self.check_button.config(state=tk.DISABLED)
        self._update_countdown_label()
        self.root.after(POLL_MS, self._poll_check, manual)

    def _poll_check(self, manual: bool) -> None:
        future = self._pending
        if future is None:
            return
        if not future.done():
            self.root.after(POLL_MS, self._poll_check, manual)
            return
        self._pending = None
        self.check_button.config(state=tk.NORMAL)
        self._last_check_time = datetime.now()
        self._update_last_check_label()
        self._update_countdown_label()
        try:
            result = future.result()
        except register.RegisterError as exc:
            self._on_check_failed(exc, manual)
        except Exception as exc:
            # A bug must not leave the old "No new messages" on screen next to a fresh check time.
            log.exception("Unexpected error during check")
            self._on_check_failed(exc, manual)
        else:
            self._on_check_succeeded(result, manual)

    def _on_check_failed(self, error: Exception, manual: bool) -> None:
        log.warning("Check failed: %s", error)
        self._last_outcome = error
        self._update_status_label()
        # An automatic check must not spam modal dialogs every few minutes when offline.
        if manual:
            messagebox.showerror(tr("error.title"), tr("error.download", error=error), parent=self.root)

    def _on_check_succeeded(self, result: register.CheckResult, manual: bool) -> None:
        self._last_outcome = result
        self._update_status_label()
        notify = should_notify(result)
        self._remember_seen(result)
        if notify:
            keys = {n.decision.key for n in result.new_decisions}
            self.new_keys |= keys
            # Read already if the user is looking at the main window right now.
            if not self.main_window_in_view():
                self.unread_keys |= keys
            # Announce first: the decisions are already stored as seen, so nothing that goes wrong
            # with the list below may keep the user from hearing about them.
            self.announce_new_decisions(result)
            self._update_unread()
        if result.decisions is not None:
            self.decisions = result.decisions
        self._refresh_list()

    def _refresh_list(self) -> None:
        self.recent = register.recent_decisions(self.decisions, self.settings.ignored_decision_kinds)
        self._update_list()

    def announce_new_decisions(self, result: register.CheckResult) -> None:
        """A desktop notification where possible; otherwise (or if it fails) the window."""
        if self.toasts is None:
            self.show_new_decisions(result)
            return
        # Ready, but hidden, for the notification's "Show list" and a click on it.
        self.show_new_decisions(result, show=False)
        self.toasts.send(self._toast(result), on_failed=lambda _exc: self._show_new_decisions_window())

    def _toast(self, result: register.CheckResult) -> Toast:
        title, message = toast_text(result)
        buttons: list[tuple[str, Callable[[], None]]] = []
        if len(result.new_decisions) == 1:
            if url := download_url(result.new_decisions[0].decision):
                buttons.append((tr("toast.download"), lambda: webbrowser.open(url)))
        else:
            buttons.append((tr("toast.show_list"), self._show_new_decisions_window))
        buttons.append((tr("toast.open_register"), self.open_register_page))
        return Toast(title, message, buttons, on_clicked=self._show_new_decisions_window)

    def _show_new_decisions_window(self) -> None:
        window = self.new_decisions_window
        if window is not None and window.window.winfo_exists():
            window.show()
        else:
            self.show_window()

    def show_new_decisions(self, result: register.CheckResult, *, show: bool = True) -> None:
        """Show the new decisions; if the window is still open from an earlier check, add them on top."""
        window = self.new_decisions_window
        if window is None or not window.window.winfo_exists():
            window = self.new_decisions_window = NewDecisionsWindow(self, hidden=not show)
        window.add(result)
        if show:
            window.show()

    def open_register_page(self) -> None:
        webbrowser.open(self.page_url)

    def _remember_seen(self, result: register.CheckResult) -> None:
        self.validators = result.validators
        if not isinstance(result.seen, register.Seen) or result.seen == self.seen:
            return
        self.seen = result.seen
        try:
            save_seen(self.state_file, result.seen)
        except OSError as exc:
            # Not fatal: the app still remembers it until it is closed.
            log.error("Cannot write %s: %s", self.state_file, exc)

    # --- new versions of the program -------------------------------------------
    def _update_check_due(self, now: datetime | None = None) -> bool:
        last = self._last_update_check
        if last is None:
            return True
        now = now or datetime.now()
        # Wall-clock time, so a computer that slept through the night asks when it wakes up; a clock
        # set back would otherwise postpone the next check until it caught up.
        return now < last or (now - last).total_seconds() >= self._update_interval_seconds

    def check_for_updates(self) -> None:
        """Help > Check for updates: ask GitHub now and show the answer, whatever it is."""
        self.start_update_check(manual=True)

    @staticmethod
    def _fetch_update(url: str) -> updates.UpdateCheck:
        # Looked up at call time, so tests can replace updates.check_for_update.
        return updates.check_for_update(url)

    def start_update_check(self, *, manual: bool) -> None:
        if manual:
            self._update_manual = True
        if self._update_pending is not None:
            return  # the running request answers the user too
        # Set at the start, so a failing check is not repeated every second but in a day.
        self._last_update_check = datetime.now()
        self._update_pending = run_in_daemon_thread(self._fetch_update, self.updates_url)
        self.root.after(POLL_MS, self._poll_update_check)

    def _poll_update_check(self) -> None:
        future = self._update_pending
        if future is None:
            return
        if not future.done():
            self.root.after(POLL_MS, self._poll_update_check)
            return
        self._update_pending = None
        manual, self._update_manual = self._update_manual, False
        try:
            check = future.result()
        except Exception as exc:
            if isinstance(exc, updates.UpdateError):
                log.warning("Update check failed: %s", exc)
                message = str(exc)
            else:
                log.exception("Unexpected error during the update check")
                message = tr("updates.error.unexpected", error=exc)
            # An automatic check fails quietly and is tried again in an hour: e.g. a program started
            # with the system before the network was up must not wait a whole day.
            self._update_interval_seconds = updates.RETRY_AFTER_ERROR_SECONDS
            if manual:
                messagebox.showerror(tr("updates.title"), tr("updates.failed", error=message), parent=self.root)
            return
        self._update_interval_seconds = updates.CHECK_INTERVAL_SECONDS
        if not manual and not self.settings.check_for_updates:
            # Switched off while GitHub was being asked: say nothing.
            log.info("Update check switched off meanwhile, ignoring its answer")
            return
        self._on_update_checked(check, manual)

    def _on_update_checked(self, check: updates.UpdateCheck, manual: bool) -> None:
        current = updates.format_version(check.current)
        latest = check.latest
        if latest is None or not check.update_available:
            log.info("No newer version (newest released: %s)", latest.tag if latest else "none")
            if manual:
                text = tr("updates.up_to_date" if latest else "updates.no_releases", current=current)
                messagebox.showinfo(tr("updates.title"), text, parent=self.root)
            return
        log.info("A newer version is available: %s", latest.tag)
        already_told = self.notified_version is not None and self.notified_version >= latest.version
        self._remember_notified(latest.version)
        if manual:
            self._update_question = None  # answered right now instead
            self._ask_to_open_release(latest, current)
        elif not already_told:
            self.announce_update(latest, current)

    def announce_update(self, release: updates.Release, current: str) -> None:
        """A desktop notification with a button to the release page; a question where that fails."""
        if self.toasts is None:
            self._ask_when_window_shown(release, current)
            return

        def open_page() -> None:
            self.open_url(release.page_url)

        toast = Toast(
            tr("toast.update.title", latest=release.version_text),
            tr("toast.update", current=current),
            [(tr("toast.update.open"), open_page)],
            on_clicked=open_page,
        )
        self.toasts.send(toast, on_failed=lambda _exc: self._ask_when_window_shown(release, current))

    def _ask_when_window_shown(self, release: updates.Release, current: str) -> None:
        """The question of an automatic check, put off while the main window is hidden in the tray.

        A dialog of a hidden (withdrawn) window may open behind other windows or pop up out of
        nowhere; it is asked once the user opens the window (checked every second in _tick).
        """
        self._update_question = (release, current)
        self._ask_postponed_update_question()

    def _ask_postponed_update_question(self) -> None:
        if self._update_question is None:
            return
        try:
            shown = self.root.state() == "normal"
        except tk.TclError:
            return
        if shown:
            release, current = self._update_question
            self._update_question = None
            self._ask_to_open_release(release, current)

    def _ask_to_open_release(self, release: updates.Release, current: str) -> None:
        text = tr("updates.available", latest=release.version_text, current=current)
        if messagebox.askyesno(tr("updates.title"), text, parent=self.root):
            self.open_url(release.page_url)

    def _remember_notified(self, version: updates.Version) -> None:
        if self.notified_version is not None and self.notified_version >= version:
            return
        self.notified_version = version
        try:
            updates.save_notified_version(self.updates_file, version)
        except OSError as exc:
            # Not fatal: the version is announced again after a restart.
            log.error("Cannot write %s: %s", self.updates_file, exc)


class HelpWindow:
    """How to use the program: a scrollable, read-only text in sections, in the current language."""

    SECTIONS = (
        "intro",
        "source",
        "checking",
        "list",
        "notifications",
        "tray",
        "kinds",
        "settings",
        "autostart",
        "updates",
        "files",
        "problems",
    )
    WIDTH = 680
    HEIGHT = 560

    def __init__(self, app: CheckGifApp) -> None:
        self.app = app
        self.window = tk.Toplevel(app.root)
        center_window(self.window, self.WIDTH, self.HEIGHT)
        self.window.minsize(420, 300)
        set_window_icon(self.window, "main.ico")
        self.window.bind("<Escape>", lambda _event: self.close())
        app.bind_help_key(self.window)
        self.window.protocol("WM_DELETE_WINDOW", self.close)

        frame = ttk.Frame(self.window, padding=(12, 10))
        frame.pack(fill=tk.BOTH, expand=True)
        buttons = ttk.Frame(frame)
        buttons.pack(side=tk.BOTTOM, fill=tk.X, pady=(8, 0))
        self.report_button = ttk.Button(buttons, command=lambda: app.report_problem(self.window))
        self.report_button.pack(side=tk.LEFT)
        self.close_button = ttk.Button(buttons, command=self.close)
        self.close_button.pack(side=tk.RIGHT)

        body = ttk.Frame(frame)
        body.pack(fill=tk.BOTH, expand=True)
        self.text = tk.Text(
            body,
            wrap=tk.WORD,
            relief=tk.FLAT,
            borderwidth=0,
            highlightthickness=0,
            padx=6,
            pady=4,
            cursor="arrow",
            font=app.fonts.body,
            spacing2=2,
        )
        scrollbar = ttk.Scrollbar(body, orient=tk.VERTICAL, command=self.text.yview)
        self.text.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.text.tag_configure("heading", font=app.fonts.strong, spacing1=10, spacing3=4)
        self.update_texts()
        self.update_colours()
        self.close_button.focus_set()

    def values(self) -> dict[str, object]:
        """The numbers and paths the help text mentions: taken from the program, so they stay true."""
        return {
            "default_minutes": DEFAULT_INTERVAL_SECONDS // 60,
            "min_minutes": MIN_INTERVAL_SECONDS // 60,
            "max_minutes": MAX_INTERVAL_SECONDS // 60,
            "recent": register.RECENT_LIMIT,
            "config_dir": self.app.settings_file.parent,
        }

    def update_texts(self) -> None:
        self.window.title(tr("help.title"))
        self.report_button.config(text=tr("help.report"))
        self.close_button.config(text=tr("help.close"))
        values = self.values()
        self.text.configure(state=tk.NORMAL)
        self.text.delete("1.0", tk.END)
        for index, section in enumerate(self.SECTIONS):
            if index:
                self.text.insert(tk.END, "\n")
            self.text.insert(tk.END, tr(f"help.{section}.title") + "\n", "heading")
            self.text.insert(tk.END, tr(f"help.{section}.text", **values) + "\n")
        self.text.configure(state=tk.DISABLED)
        self.text.yview_moveto(0)

    def update_colours(self) -> None:
        # The text is a classic Tk widget: give it the colours of the theme's frames and labels.
        style = ttk.Style(self.window)
        background = style.lookup("TFrame", "background")
        foreground = style.lookup("TLabel", "foreground")
        if background:
            self.text.configure(background=background)
        if foreground:
            self.text.configure(foreground=foreground)

    def content(self) -> str:
        return self.text.get("1.0", "end-1c")

    def show(self) -> None:
        self.window.deiconify()
        self.window.lift()
        self.window.focus_force()

    def close(self) -> None:
        self.window.destroy()


def environment_text(widget: tk.Misc) -> str:
    """Python, Tk and system versions: what a bug report needs, shown in the About window."""
    try:
        tk_version = str(widget.tk.call("info", "patchlevel"))
    except tk.TclError:
        tk_version = str(tk.TkVersion)
    system = " ".join(part for part in (platform.system(), platform.release()) if part) or sys.platform
    return tr("about.environment", python=platform.python_version(), tk=tk_version, system=system)


class AboutWindow:
    """Name, version, features, licence and links of the program."""

    WIDTH = 520
    WRAP = WIDTH - 48

    def __init__(self, app: CheckGifApp) -> None:
        self.app = app
        self.window = tk.Toplevel(app.root)
        self.window.resizable(False, False)
        set_window_icon(self.window, "main.ico")
        self.window.bind("<Escape>", lambda _event: self.close())
        app.bind_help_key(self.window)
        # Centred when it opens; later (another language) only its height changes, it stays where it is.
        self.placed = False
        self.window.protocol("WM_DELETE_WINDOW", self.close)

        frame = ttk.Frame(self.window, padding=(20, 16))
        frame.pack(fill=tk.BOTH, expand=True)
        ttk.Label(frame, text=APP_NAME, font=app.fonts.title, anchor=tk.W).pack(fill=tk.X)
        self.subtitle_label = ttk.Label(frame, justify=tk.LEFT, anchor=tk.W, wraplength=self.WRAP)
        self.subtitle_label.pack(fill=tk.X)
        self.version_label = ttk.Label(frame, font=app.fonts.caption, anchor=tk.W)
        self.version_label.pack(fill=tk.X, pady=(0, 10))
        self.description_label = ttk.Label(frame, justify=tk.LEFT, anchor=tk.W, wraplength=self.WRAP)
        self.description_label.pack(fill=tk.X)
        self.features_label = ttk.Label(frame, justify=tk.LEFT, anchor=tk.W, wraplength=self.WRAP)
        self.features_label.pack(fill=tk.X, pady=(10, 10))
        self.url_label = ttk.Label(frame, text=REPOSITORY_URL, font=app.fonts.caption, anchor=tk.W)
        self.url_label.pack(fill=tk.X)
        self.license_label = ttk.Label(frame, font=app.fonts.caption, anchor=tk.W)
        self.license_label.pack(fill=tk.X)
        self.environment_label = ttk.Label(frame, font=app.fonts.caption, anchor=tk.W)
        self.environment_label.pack(fill=tk.X)

        buttons = ttk.Frame(frame)
        buttons.pack(fill=tk.X, pady=(16, 0))
        self.source_button = ttk.Button(
            buttons, command=lambda: app.open_url(REPOSITORY_URL, self.window), style=accent_button_style(self.window)
        )
        self.source_button.pack(side=tk.LEFT)
        self.report_button = ttk.Button(buttons, command=lambda: app.report_problem(self.window))
        self.report_button.pack(side=tk.LEFT, padx=(8, 0))
        self.close_button = ttk.Button(buttons, command=self.close)
        self.close_button.pack(side=tk.RIGHT)
        self.update_texts()
        self.close_button.focus_set()

    def update_texts(self) -> None:
        self.window.title(tr("about.title"))
        self.subtitle_label.config(text=tr("about.subtitle"))
        self.version_label.config(text=tr("about.version", version=__version__))
        self.description_label.config(text=tr("about.description"))
        self.features_label.config(text=tr("about.features", default_minutes=DEFAULT_INTERVAL_SECONDS // 60))
        self.license_label.config(text=tr("about.license"))
        self.environment_label.config(text=environment_text(self.window))
        self.source_button.config(text=tr("about.source"))
        self.report_button.config(text=tr("about.report"))
        self.close_button.config(text=tr("about.close"))
        # Its height follows the texts (another language may need more lines).
        self.window.update_idletasks()
        height = self.window.winfo_reqheight()
        if self.placed:
            self.window.geometry(f"{self.WIDTH}x{height}")
        else:
            center_window(self.window, self.WIDTH, height)
            self.placed = True

    def show(self) -> None:
        self.window.deiconify()
        self.window.lift()
        self.window.focus_force()

    def close(self) -> None:
        self.window.destroy()


class NewDecisionsWindow:
    """Lists the new decisions, each with a "Download decision" button.

    Not modal, so several decisions can be downloaded one after another. Decisions found by a
    later check while it is still open are added on top instead of opening a second window.
    """

    WIDTH = 640
    HEIGHT = 480
    WHEEL_EVENTS = ("<MouseWheel>", "<Button-4>", "<Button-5>")

    def __init__(self, app: CheckGifApp, *, hidden: bool = False) -> None:
        self.app = app
        # Newest first: (decision, the day the check judged "today" by, when the check found it).
        self.entries: list[tuple[register.NewDecision, date, datetime | None]] = []
        self.download_buttons: list[tuple[register.Decision, ttk.Button]] = []
        self.window = tk.Toplevel(app.root)
        # False while it waits, hidden, for a click on the notification.
        self.shown = not hidden
        if hidden:
            self.window.withdraw()
        center_window(self.window, self.WIDTH, self.HEIGHT)
        self.window.minsize(400, 250)
        set_window_icon(self.window, "main.ico")
        self.window.bind("<Escape>", lambda _event: self.close())
        app.bind_help_key(self.window)
        self.window.protocol("WM_DELETE_WINDOW", self.close)

        frame = ttk.Frame(self.window, padding=(12, 10))
        frame.pack(fill=tk.BOTH, expand=True)
        self.header = ttk.Label(frame, font=app.fonts.strong, anchor=tk.W)
        self.header.pack(fill=tk.X, pady=(0, 6))
        buttons = ttk.Frame(frame)
        buttons.pack(side=tk.BOTTOM, fill=tk.X, pady=(8, 0))
        self.open_page_button = ttk.Button(buttons, command=app.open_register_page)
        self.open_page_button.pack(side=tk.LEFT)
        self.close_button = ttk.Button(buttons, command=self.close)
        self.close_button.pack(side=tk.RIGHT)

        # The list scrolls: after a long weekend it may not fit on the screen.
        body = ttk.Frame(frame)
        body.pack(fill=tk.BOTH, expand=True)
        self.canvas = tk.Canvas(body, highlightthickness=0, borderwidth=0)
        scrollbar = ttk.Scrollbar(body, orient=tk.VERTICAL, command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.list_frame = ttk.Frame(self.canvas)
        list_item = self.canvas.create_window(0, 0, window=self.list_frame, anchor=tk.NW)
        self.list_frame.bind("<Configure>", lambda _event: self.canvas.configure(scrollregion=self.canvas.bbox(tk.ALL)))
        self.canvas.bind("<Configure>", lambda event: self.canvas.itemconfigure(list_item, width=event.width))
        # The wheel event goes to the widget under the pointer, not to the canvas. Every widget
        # of this window has the window in its bindtags, so one binding here covers the whole
        # list without a global bind_all (which would take the wheel from every other window).
        for sequence in self.WHEEL_EVENTS:
            self.window.bind(sequence, self._on_mouse_wheel)
        self._update_static_texts()
        self.update_colours()

    def _update_static_texts(self) -> None:
        self.window.title(tr("decisions.title"))
        self.header.config(text=tr("decisions.header"))
        self.open_page_button.config(text=tr("decisions.open_page"))
        self.close_button.config(text=tr("decisions.close"))

    def update_texts(self) -> None:
        """Rewrite the window in the current language (after it was changed in the settings)."""
        self._update_static_texts()
        self._rebuild()

    def update_colours(self) -> None:
        # The canvas is a classic Tk widget: give it the background of the theme's frames.
        background = ttk.Style(self.window).lookup("TFrame", "background")
        if background:
            self.canvas.configure(background=background)

    def add(self, result: register.CheckResult) -> None:
        today = result.today or date.today()
        known = {new_decision.decision.key for new_decision, _, _ in self.entries}
        added = [(n, today, result.checked_at) for n in result.new_decisions if n.decision.key not in known]
        self.entries[:0] = added
        self._rebuild()

    def _rebuild(self) -> None:
        for child in self.list_frame.winfo_children():
            child.destroy()
        self.download_buttons = []
        for new_decision, today, found_at in self.entries[:MAX_LISTED]:
            item = ttk.Frame(self.list_frame)
            item.pack(fill=tk.X, pady=4)
            url = download_url(new_decision.decision)
            button = ttk.Button(
                item,
                text=tr("decisions.download"),
                state=tk.NORMAL if url else tk.DISABLED,
                command=(lambda u=url: webbrowser.open(u)) if url else None,
            )
            button.pack(side=tk.RIGHT, anchor=tk.N, padx=(8, 0))
            self.download_buttons.append((new_decision.decision, button))
            ttk.Label(
                item,
                text=entry_text(new_decision, today, found_at),
                justify=tk.LEFT,
                anchor=tk.W,
                wraplength=self.WIDTH - 220,
            ).pack(side=tk.LEFT, fill=tk.X, expand=True)
        hidden = len(self.entries) - MAX_LISTED
        if hidden > 0:
            ttk.Label(self.list_frame, text=tr("decisions.more", count=hidden), anchor=tk.W).pack(fill=tk.X, pady=4)
        self.canvas.yview_moveto(0)

    def _on_mouse_wheel(self, event: tk.Event) -> None:
        try:
            if event.widget.winfo_toplevel() is not self.window:
                return
        except AttributeError, tk.TclError:
            return
        if event.num == 4 or event.delta > 0:
            self.canvas.yview_scroll(-1, "units")
        elif event.num == 5 or event.delta < 0:
            self.canvas.yview_scroll(1, "units")

    def show(self) -> None:
        # Like the old message box: come to the front, the user should notice new decisions.
        self.shown = True
        self.window.deiconify()
        self.window.lift()
        self.window.focus_force()
        self.app._mark_read()

    def close(self) -> None:
        self.window.destroy()


class SettingsWindow:
    def __init__(self, app: CheckGifApp) -> None:
        self.app = app
        current = app.settings
        self.window = tk.Toplevel(app.root)
        self.window.title(tr("settings.title"))
        self.window.resizable(False, False)
        set_window_icon(self.window, "settings.ico")
        app.bind_help_key(self.window)

        self.automatic_checking = tk.IntVar(value=int(current.automatic_checking))
        self.interval = tk.StringVar(value=str(current.interval_seconds))
        self.reset_after_manual = tk.IntVar(value=int(current.reset_timer_after_manual_check))
        self.confirm_exit = tk.IntVar(value=int(current.confirm_exit))
        self.language = tk.StringVar(value=current.language)
        self.theme = tk.StringVar(value=current.theme)
        # Read from the system, not from settings.json: the entry may have been removed by hand.
        self.autostart_was_enabled = self._autostart_enabled()
        self.start_with_system = tk.IntVar(value=int(self.autostart_was_enabled))
        self.check_for_updates = tk.IntVar(value=int(current.check_for_updates))
        # One checkbox per kind of decision, ticked = notify. A kind switched off in settings.json
        # but no longer in DECISION_KINDS still gets a checkbox, so it can be switched back on.
        ignored = set(current.ignored_decision_kinds)
        known = {register.normalize_kind(kind) for kind in register.DECISION_KINDS}
        kinds = [*register.DECISION_KINDS, *(k for k in sorted(ignored) if register.normalize_kind(k) not in known)]
        ignored_normalized = {register.normalize_kind(kind) for kind in ignored}
        self.notify_about = {
            kind: tk.IntVar(value=int(register.normalize_kind(kind) not in ignored_normalized)) for kind in kinds
        }

        # Four titled sections in two columns (checking, look and language, program | notifications),
        # each option on its own row with its choices side by side, and the buttons under a line.
        outer = ttk.Frame(self.window, padding=(16, 14))
        outer.pack(fill=tk.BOTH, expand=True)
        left = ttk.Frame(outer)
        left.grid(column=0, row=0, sticky=tk.NSEW, padx=(0, 12))
        right = ttk.Frame(outer)
        right.grid(column=1, row=0, sticky=tk.NSEW)
        outer.columnconfigure(0, weight=1)
        outer.columnconfigure(1, weight=1)

        def section(parent: tk.Misc, title: str) -> ttk.Labelframe:
            frame = ttk.Labelframe(parent, text=title, padding=(12, 8))
            frame.pack(fill=tk.BOTH, expand=parent is right, pady=(0, 12))
            frame.columnconfigure(1, weight=1)
            return frame

        def choices(frame: tk.Misc, row: int, label: str, variable: tk.Variable, values: Sequence[tuple[str, object]]):
            """``label`` on the left, its radio buttons side by side on the right."""
            ttk.Label(frame, text=label).grid(column=0, row=row, sticky=tk.W, padx=(0, 12), pady=3)
            buttons = ttk.Frame(frame)
            buttons.grid(column=1, row=row, sticky=tk.W, pady=3)
            for text, value in values:
                ttk.Radiobutton(buttons, text=text, variable=variable, value=value).pack(side=tk.LEFT, padx=(0, 12))

        checking = section(left, tr("settings.section.checking"))
        choices(
            checking,
            0,
            tr("settings.automatic"),
            self.automatic_checking,
            [(tr("settings.automatic.on"), 1), (tr("settings.automatic.off"), 0)],
        )
        ttk.Label(checking, text=tr("settings.interval", min=MIN_INTERVAL_SECONDS, max=MAX_INTERVAL_SECONDS)).grid(
            column=0, row=1, columnspan=2, sticky=tk.W, pady=(6, 2)
        )
        ttk.Spinbox(
            checking, textvariable=self.interval, from_=MIN_INTERVAL_SECONDS, to=MAX_INTERVAL_SECONDS, width=10
        ).grid(column=0, row=2, columnspan=2, sticky=tk.W, pady=(0, 6))
        choices(
            checking,
            3,
            tr("settings.after_manual"),
            self.reset_after_manual,
            [(tr("settings.after_manual.reset"), 1), (tr("settings.after_manual.continue"), 0)],
        )

        look = section(left, tr("settings.section.look"))
        # Each language under its own name, so it can be found whatever language is shown now.
        choices(look, 0, tr("settings.language"), self.language, list((n, c) for c, n in i18n.LANGUAGE_NAMES.items()))
        choices(look, 1, tr("settings.theme"), self.theme, [(tr(f"settings.theme.{t}"), t) for t in THEMES])

        program = section(left, tr("settings.section.program"))
        choices(
            program,
            0,
            tr("settings.confirm_exit"),
            self.confirm_exit,
            [(tr("settings.yes"), 1), (tr("settings.no"), 0)],
        )
        ttk.Label(program, text=tr("settings.autostart")).grid(column=0, row=1, sticky=tk.W, padx=(0, 12), pady=3)
        self.start_with_system_box = ttk.Checkbutton(
            program,
            text=tr("settings.autostart.box") if app.autostart else tr("settings.autostart.unsupported"),
            variable=self.start_with_system,
            state=tk.NORMAL if app.autostart else tk.DISABLED,
        )
        self.start_with_system_box.grid(column=1, row=1, sticky=tk.W, pady=3)
        ttk.Label(program, text=tr("settings.updates")).grid(column=0, row=2, sticky=tk.W, padx=(0, 12), pady=3)
        ttk.Checkbutton(program, text=tr("settings.updates.box"), variable=self.check_for_updates).grid(
            column=1, row=2, sticky=tk.W, pady=3
        )

        notifications = section(right, tr("settings.section.kinds"))
        for kind, variable in self.notify_about.items():
            ttk.Checkbutton(notifications, text=kind, variable=variable).pack(anchor=tk.W, pady=3)
        ttk.Label(
            notifications, text=tr("settings.kinds.note"), font=app.fonts.caption, wraplength=260, justify=tk.LEFT
        ).pack(anchor=tk.W, pady=(8, 0))

        ttk.Separator(outer).grid(column=0, row=1, columnspan=2, sticky=tk.EW, pady=(0, 12))
        buttons = ttk.Frame(outer)
        buttons.grid(column=0, row=2, columnspan=2, sticky=tk.EW)
        ttk.Button(buttons, text=tr("settings.defaults"), command=self.set_defaults).pack(side=tk.LEFT)
        ttk.Button(buttons, text=tr("settings.save"), style=accent_button_style(outer), command=self.save).pack(
            side=tk.RIGHT
        )
        ttk.Button(buttons, text=tr("settings.close"), command=self.window.destroy).pack(side=tk.RIGHT, padx=(0, 8))
        # Sized to its content (the font differs between systems), then centred.
        self.window.update_idletasks()
        center_window(self.window, self.window.winfo_reqwidth(), self.window.winfo_reqheight())

    def set_defaults(self) -> None:
        defaults = Settings()
        self.automatic_checking.set(int(defaults.automatic_checking))
        self.interval.set(str(DEFAULT_INTERVAL_SECONDS))
        self.reset_after_manual.set(int(defaults.reset_timer_after_manual_check))
        self.confirm_exit.set(int(defaults.confirm_exit))
        self.language.set(defaults.language)
        self.theme.set(defaults.theme)
        self.start_with_system.set(0)
        self.check_for_updates.set(int(defaults.check_for_updates))
        for variable in self.notify_about.values():
            variable.set(1)

    def _autostart_enabled(self) -> bool:
        if self.app.autostart is None:
            return False
        try:
            return self.app.autostart.is_enabled()
        except OSError as exc:
            log.warning("Cannot read the autostart entry: %s", exc)
            return False

    def _apply_autostart(self) -> None:
        wanted = bool(self.start_with_system.get())
        if self.app.autostart is None or wanted == self.autostart_was_enabled:
            return
        if wanted:
            self.app.autostart.enable()
        else:
            self.app.autostart.disable()
        self.autostart_was_enabled = wanted

    def save(self) -> None:
        ignored = tuple(kind for kind, variable in self.notify_about.items() if not variable.get())
        if len(ignored) == len(self.notify_about):
            messagebox.showwarning(tr("settings.warning.title"), tr("settings.warning.no_kind"), parent=self.window)
            return
        interval, is_number = parse_interval(self.interval.get())
        if not is_number:
            messagebox.showwarning(
                tr("settings.warning.title"), tr("settings.warning.not_number", interval=interval), parent=self.window
            )
        settings = Settings(
            automatic_checking=bool(self.automatic_checking.get()),
            interval_seconds=interval,
            reset_timer_after_manual_check=bool(self.reset_after_manual.get()),
            confirm_exit=bool(self.confirm_exit.get()),
            ignored_decision_kinds=ignored,
            language=self.language.get(),
            theme=self.theme.get(),
            check_for_updates=bool(self.check_for_updates.get()),
        )
        try:
            self.app.apply_settings(settings)
        except OSError as exc:
            messagebox.showerror(tr("error.title"), tr("settings.error.save", error=exc), parent=self.window)
            return
        try:
            self._apply_autostart()
        except OSError as exc:
            messagebox.showerror(tr("error.title"), tr("settings.error.autostart", error=exc), parent=self.window)
            return
        messagebox.showinfo(tr("settings.saved.title"), tr("settings.saved"), parent=self.window)
        self.window.destroy()


def main(argv: Sequence[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    args = list(sys.argv[1:] if argv is None else argv)
    root = tk.Tk()
    CheckGifApp(
        root,
        paths.settings_path(),
        state_file=paths.state_path(),
        updates_file=paths.updates_path(),
        legacy_settings_files=tuple(paths.legacy_settings_paths()),
        system_autostart=autostart.system_autostart(),
        # The autostart entry starts the program in the tray (see check_gif.autostart).
        start_hidden=autostart.MINIMIZED_FLAG in args,
    )
    root.mainloop()
