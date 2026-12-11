"""Tkinter user interface of Check_GIF."""

from __future__ import annotations

import logging
import threading
import tkinter as tk
import webbrowser
from collections.abc import Callable
from concurrent.futures import Future
from datetime import date, datetime
from pathlib import Path
from tkinter import messagebox

from check_gif import autostart, i18n, paths, register
from check_gif.i18n import tr
from check_gif.logic import (
    MAX_LISTED,
    Countdown,
    download_url,
    entry_text,
    filter_warning,
    should_notify,
    status_text,
)
from check_gif.settings import (
    DEFAULT_INTERVAL_SECONDS,
    MAX_INTERVAL_SECONDS,
    MIN_INTERVAL_SECONDS,
    Settings,
    load_settings,
    parse_interval,
    save_settings,
)
from check_gif.state import load_seen, save_seen

log = logging.getLogger(__name__)

POLL_MS = 100
REPOSITORY_URL = "https://github.com/olekstomek/Scraping-information-from-GIF-website"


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


class CheckGifApp:
    WIDTH = 420
    HEIGHT = 150

    def __init__(
        self,
        root: tk.Tk,
        settings_file: Path,
        url: str = register.URL,
        page_url: str = register.PAGE_URL,
        state_file: Path | None = None,
        legacy_settings_files: tuple[Path, ...] = (),
        system_autostart: autostart.Autostart | None = None,
    ) -> None:
        self.root = root
        # None where the system has no supported autostart (the option is then disabled).
        self.autostart = system_autostart
        self.settings_file = settings_file
        self.state_file = state_file or settings_file.with_name(paths.STATE_FILE)
        self.url = url
        self.page_url = page_url
        self.settings = load_settings(settings_file, legacy_settings_files)
        i18n.set_language(self.settings.language)
        self.countdown = Countdown(self.settings.interval_seconds)
        self.seen = load_seen(self.state_file)
        # ETag / Last-Modified of the last download, so an unchanged register is not downloaded again.
        # Kept in memory only: after a restart the first check downloads the whole file.
        self.validators: register.Validators | None = None
        self.settings_window: SettingsWindow | None = None
        self.new_decisions_window: NewDecisionsWindow | None = None
        self._pending: Future[register.CheckResult] | None = None
        # What the status line shows, kept so it can be shown again in another language:
        # None = nothing checked yet, a CheckResult, or an exception of the failed check.
        self._last_outcome: register.CheckResult | Exception | None = None
        self._last_check_time: datetime | None = None

        root.title("Check_GIF")
        center_window(root, self.WIDTH, self.HEIGHT)
        root.minsize(self.WIDTH, self.HEIGHT)
        set_window_icon(root, "main.ico")
        root.protocol("WM_DELETE_WINDOW", self.confirm_quit)

        self.status_label = tk.Label(root, font=("Helvetica", 18))
        self.status_label.pack()
        self.last_check_label = tk.Label(root, font=("Helvetica", 9))
        self.last_check_label.pack()
        self.check_icon = tk.PhotoImage(master=root, file=str(resource_dir() / "check_icon.png"))
        self.check_button = tk.Button(
            root,
            image=self.check_icon,
            compound="left",
            activebackground="green",
            bg="white",
            command=self.manual_check,
        )
        self.check_button.pack()
        # Shown only while some kinds of decision are switched off (packed below the countdown).
        self.filter_label = tk.Label(
            root, fg="#b35900", justify=tk.LEFT, wraplength=self.WIDTH - 20, font=("Helvetica", 9)
        )
        self.countdown_label = tk.Label(root)
        self.countdown_label.pack(side=tk.BOTTOM)
        self._update_texts()
        self.root.after(1000, self._tick)
        self.start_check(manual=False)

    # --- texts ------------------------------------------------------------
    def _update_texts(self) -> None:
        """(Re)write every text of the main window in the current language."""
        self.root.config(menu=self._create_menu())
        self.check_button.config(text=tr("button.check"))
        self._update_status_label()
        self._update_last_check_label()
        self._update_countdown_label()
        self._update_filter_label()

    def _update_status_label(self) -> None:
        outcome = self._last_outcome
        if isinstance(outcome, Exception):
            self.status_label.config(text=tr("status.failed"), fg="red")
        elif outcome is None:
            self.status_label.config(text=tr("status.none"), fg="black")
        else:
            self.status_label.config(text=status_text(outcome), fg="black")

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
        menubar.add_command(label=tr("menu.about"), command=self.about)
        return menubar

    def about(self) -> None:
        messagebox.showinfo(tr("about.title"), tr("about.text", url=REPOSITORY_URL), parent=self.root)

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
        self.settings = settings
        self.countdown.interval = settings.interval_seconds
        if language_changed:
            # The new language is used right away: the main window and an open list of new
            # decisions are rewritten (the settings window closes after saving anyway).
            i18n.set_language(settings.language)
            self._update_texts()
            window = self.new_decisions_window
            if window is not None and window.window.winfo_exists():
                window.update_texts()
        else:
            self._update_countdown_label()
            self._update_filter_label()

    def _update_filter_label(self) -> None:
        text = filter_warning(self.settings.ignored_decision_kinds)
        if text:
            self.filter_label.config(text=text)
            self.filter_label.pack(side=tk.BOTTOM, fill=tk.X, padx=10, pady=(0, 6), before=self.countdown_label)
        else:
            self.filter_label.pack_forget()
        # Grow the window if needed, so the warning is never cut off.
        self.root.update_idletasks()
        height = max(self.HEIGHT, self.root.winfo_reqheight())
        self.root.minsize(self.WIDTH, height)
        if self.root.winfo_height() < height:
            self.root.geometry(f"{max(self.WIDTH, self.root.winfo_width())}x{height}")

    def confirm_quit(self) -> None:
        if not self.settings.confirm_exit or messagebox.askokcancel(
            tr("quit.title"), tr("quit.text"), parent=self.root
        ):
            self.root.destroy()

    # --- countdown --------------------------------------------------------
    def _tick(self) -> None:
        if self.countdown.tick() and self.settings.automatic_checking:
            self.start_check(manual=False)
        self._update_countdown_label()
        self.root.after(1000, self._tick)

    def _update_countdown_label(self) -> None:
        if not self.settings.automatic_checking:
            self.countdown_label.config(text=tr("countdown.disabled"), fg="red")
        elif self._pending is not None:
            self.countdown_label.config(text=tr("countdown.checking"), fg="orange")
        else:
            seconds = self.countdown.remaining
            self.countdown_label.config(
                text=tr("countdown.remaining", seconds=seconds, minutes=i18n.format_decimal(seconds / 60)), fg="green"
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
            self.show_new_decisions(result)

    def show_new_decisions(self, result: register.CheckResult) -> None:
        """Show the new decisions; if the window is still open from an earlier check, add them on top."""
        window = self.new_decisions_window
        if window is None or not window.window.winfo_exists():
            window = self.new_decisions_window = NewDecisionsWindow(self)
        window.add(result)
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


class NewDecisionsWindow:
    """Lists the new decisions, each with a "Download decision" button.

    Not modal, so several decisions can be downloaded one after another. Decisions found by a
    later check while it is still open are added on top instead of opening a second window.
    """

    WIDTH = 640
    HEIGHT = 480
    WHEEL_EVENTS = ("<MouseWheel>", "<Button-4>", "<Button-5>")

    def __init__(self, app: CheckGifApp) -> None:
        self.app = app
        # Newest first: (decision, the day the check judged "today" by, when the check found it).
        self.entries: list[tuple[register.NewDecision, date, datetime | None]] = []
        self.download_buttons: list[tuple[register.Decision, tk.Button]] = []
        self.window = tk.Toplevel(app.root)
        center_window(self.window, self.WIDTH, self.HEIGHT)
        self.window.minsize(400, 250)
        set_window_icon(self.window, "main.ico")
        self.window.bind("<Escape>", lambda _event: self.close())
        self.window.protocol("WM_DELETE_WINDOW", self.close)

        self.header = tk.Label(self.window, font=("Helvetica", 10, "bold"), anchor=tk.W)
        self.header.pack(fill=tk.X, padx=8, pady=(8, 4))
        buttons = tk.Frame(self.window)
        buttons.pack(side=tk.BOTTOM, fill=tk.X, padx=8, pady=8)
        self.open_page_button = tk.Button(buttons, command=app.open_register_page)
        self.open_page_button.pack(side=tk.LEFT)
        self.close_button = tk.Button(buttons, command=self.close)
        self.close_button.pack(side=tk.RIGHT)

        # The list scrolls: after a long weekend it may not fit on the screen.
        body = tk.Frame(self.window)
        body.pack(fill=tk.BOTH, expand=True, padx=8)
        self.canvas = tk.Canvas(body, highlightthickness=0)
        scrollbar = tk.Scrollbar(body, orient=tk.VERTICAL, command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.list_frame = tk.Frame(self.canvas)
        list_item = self.canvas.create_window(0, 0, window=self.list_frame, anchor=tk.NW)
        self.list_frame.bind("<Configure>", lambda _event: self.canvas.configure(scrollregion=self.canvas.bbox(tk.ALL)))
        self.canvas.bind("<Configure>", lambda event: self.canvas.itemconfigure(list_item, width=event.width))
        # The wheel event goes to the widget under the pointer, not to the canvas. Every widget
        # of this window has the window in its bindtags, so one binding here covers the whole
        # list without a global bind_all (which would take the wheel from every other window).
        for sequence in self.WHEEL_EVENTS:
            self.window.bind(sequence, self._on_mouse_wheel)
        self._update_static_texts()

    def _update_static_texts(self) -> None:
        self.window.title(tr("decisions.title"))
        self.header.config(text=tr("decisions.header"))
        self.open_page_button.config(text=tr("decisions.open_page"))
        self.close_button.config(text=tr("decisions.close"))

    def update_texts(self) -> None:
        """Rewrite the window in the current language (after it was changed in the settings)."""
        self._update_static_texts()
        self._rebuild()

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
            item = tk.Frame(self.list_frame)
            item.pack(fill=tk.X, pady=4)
            url = download_url(new_decision.decision)
            button = tk.Button(
                item,
                text=tr("decisions.download"),
                state=tk.NORMAL if url else tk.DISABLED,
                command=(lambda u=url: webbrowser.open(u)) if url else None,
            )
            button.pack(side=tk.RIGHT, anchor=tk.N, padx=(8, 0))
            self.download_buttons.append((new_decision.decision, button))
            tk.Label(
                item,
                text=entry_text(new_decision, today, found_at),
                justify=tk.LEFT,
                anchor=tk.W,
                wraplength=self.WIDTH - 220,
            ).pack(side=tk.LEFT, fill=tk.X, expand=True)
        hidden = len(self.entries) - MAX_LISTED
        if hidden > 0:
            tk.Label(self.list_frame, text=tr("decisions.more", count=hidden), anchor=tk.W).pack(fill=tk.X, pady=4)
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
        self.window.deiconify()
        self.window.lift()
        self.window.focus_force()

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

        self.automatic_checking = tk.IntVar(value=int(current.automatic_checking))
        self.interval = tk.StringVar(value=str(current.interval_seconds))
        self.reset_after_manual = tk.IntVar(value=int(current.reset_timer_after_manual_check))
        self.confirm_exit = tk.IntVar(value=int(current.confirm_exit))
        self.language = tk.StringVar(value=current.language)
        # Read from the system, not from settings.json: the entry may have been removed by hand.
        self.autostart_was_enabled = self._autostart_enabled()
        self.start_with_system = tk.IntVar(value=int(self.autostart_was_enabled))
        # One checkbox per kind of decision, ticked = notify. A kind switched off in settings.json
        # but no longer in DECISION_KINDS still gets a checkbox, so it can be switched back on.
        ignored = set(current.ignored_decision_kinds)
        known = {register.normalize_kind(kind) for kind in register.DECISION_KINDS}
        kinds = [*register.DECISION_KINDS, *(k for k in sorted(ignored) if register.normalize_kind(k) not in known)]
        ignored_normalized = {register.normalize_kind(kind) for kind in ignored}
        self.notify_about = {
            kind: tk.IntVar(value=int(register.normalize_kind(kind) not in ignored_normalized)) for kind in kinds
        }

        w = self.window
        tk.Label(w, text=tr("settings.automatic")).grid(column=0, row=0, rowspan=2, sticky=tk.W)
        tk.Radiobutton(w, text=tr("settings.automatic.on"), variable=self.automatic_checking, value=1).grid(
            column=1, row=0, sticky=tk.W
        )
        tk.Radiobutton(w, text=tr("settings.automatic.off"), variable=self.automatic_checking, value=0).grid(
            column=1, row=1, sticky=tk.W
        )

        tk.Label(w, text=tr("settings.interval", min=MIN_INTERVAL_SECONDS, max=MAX_INTERVAL_SECONDS)).grid(
            column=0, row=3, sticky=tk.W
        )
        tk.Spinbox(w, textvariable=self.interval, from_=MIN_INTERVAL_SECONDS, to=MAX_INTERVAL_SECONDS).grid(
            column=1, row=3
        )

        tk.Label(w, text=tr("settings.after_manual")).grid(column=0, row=4, rowspan=2, sticky=tk.W)
        tk.Radiobutton(w, text=tr("settings.after_manual.reset"), variable=self.reset_after_manual, value=1).grid(
            column=1, row=4, sticky=tk.W
        )
        tk.Radiobutton(w, text=tr("settings.after_manual.continue"), variable=self.reset_after_manual, value=0).grid(
            column=1, row=5, sticky=tk.W
        )

        # Each language under its own name, so it can be found whatever language is shown now.
        tk.Label(w, text=tr("settings.language")).grid(column=0, row=6, rowspan=2, sticky=tk.NW)
        for row, (code, name) in enumerate(i18n.LANGUAGE_NAMES.items(), start=6):
            tk.Radiobutton(w, text=name, variable=self.language, value=code).grid(column=1, row=row, sticky=tk.W)

        tk.Label(w, text=tr("settings.confirm_exit")).grid(column=0, row=8, rowspan=2, sticky=tk.W)
        tk.Radiobutton(w, text=tr("settings.yes"), variable=self.confirm_exit, value=1).grid(
            column=1, row=8, sticky=tk.W
        )
        tk.Radiobutton(w, text=tr("settings.no"), variable=self.confirm_exit, value=0).grid(
            column=1, row=9, sticky=tk.W
        )

        tk.Label(w, text=tr("settings.autostart")).grid(column=0, row=10, sticky=tk.W)
        self.start_with_system_box = tk.Checkbutton(
            w,
            text=tr("settings.autostart.box") if app.autostart else tr("settings.autostart.unsupported"),
            variable=self.start_with_system,
            state=tk.NORMAL if app.autostart else tk.DISABLED,
        )
        self.start_with_system_box.grid(column=1, row=10, sticky=tk.W)

        first_kind_row = 11
        tk.Label(w, text=tr("settings.kinds"), justify=tk.LEFT).grid(
            column=0, row=first_kind_row, rowspan=len(kinds), sticky=tk.NW
        )
        for row, (kind, variable) in enumerate(self.notify_about.items(), start=first_kind_row):
            tk.Checkbutton(w, text=kind, variable=variable).grid(column=1, row=row, sticky=tk.W)

        buttons_row = first_kind_row + len(kinds)
        # One frame for both, so a longer translation pushes the column wider instead of overlapping.
        left_buttons = tk.Frame(w)
        left_buttons.grid(column=0, row=buttons_row, sticky=tk.EW, padx=10, pady=10)
        tk.Button(left_buttons, text=tr("settings.defaults"), command=self.set_defaults).pack(side=tk.LEFT)
        tk.Button(left_buttons, text=tr("settings.close"), command=self.window.destroy).pack(
            side=tk.RIGHT, padx=(10, 0)
        )
        tk.Button(w, text=tr("settings.save"), font=("Verdana", 9, "bold"), background="blue", command=self.save).grid(
            column=1, row=buttons_row, sticky=tk.E, padx=9, pady=9
        )
        # Sized to its content (the font differs between systems), then centred.
        w.update_idletasks()
        center_window(w, w.winfo_reqwidth(), w.winfo_reqheight())

    def set_defaults(self) -> None:
        defaults = Settings()
        self.automatic_checking.set(int(defaults.automatic_checking))
        self.interval.set(str(DEFAULT_INTERVAL_SECONDS))
        self.reset_after_manual.set(int(defaults.reset_timer_after_manual_check))
        self.confirm_exit.set(int(defaults.confirm_exit))
        self.language.set(defaults.language)
        self.start_with_system.set(0)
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


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    root = tk.Tk()
    CheckGifApp(
        root,
        paths.settings_path(),
        state_file=paths.state_path(),
        legacy_settings_files=tuple(paths.legacy_settings_paths()),
        system_autostart=autostart.system_autostart(),
    )
    root.mainloop()
