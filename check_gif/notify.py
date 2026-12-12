"""Native desktop notifications ("toasts") with buttons, through desktop-notifier.

* Windows 10/11: WinRT toast notifications (in the Action Center too),
* Linux: the freedesktop notification service over D-Bus (GNOME, KDE, XFCE...); whether the
  buttons are shown depends on the desktop.

desktop-notifier is asynchronous and its D-Bus backend needs a running asyncio loop to report
clicks, so it lives in a loop of its own in a daemon thread. Everything it reports back (a click,
a button, a failure) is put on a queue and called from Tk's thread, because Tk must only be used
from the thread that created it.

If notifications cannot be sent (no notification service, the library is missing, macOS, which
would need the main thread), the app shows its "new decisions" window instead, as before.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import queue
import sys
import threading
import tkinter as tk
from collections.abc import Callable, Sequence
from concurrent.futures import Future
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from check_gif import APP_NAME

log = logging.getLogger(__name__)

POLL_MS = 100
# Platforms where desktop-notifier can run off the main thread.
SUPPORTED_PLATFORMS = ("win32", "linux")


class NotificationError(Exception):
    """A desktop notification was not shown."""


@dataclass(frozen=True, slots=True)
class Toast:
    title: str
    message: str
    # (label, called in the Tk thread when pressed)
    buttons: Sequence[tuple[str, Callable[[], None]]] = ()
    on_clicked: Callable[[], None] | None = None


class Toasts:
    """Sends :class:`Toast` s. ``notifier_factory`` builds the desktop-notifier object inside the
    notifications' own event loop; tests pass a fake one."""

    def __init__(self, root: tk.Misc, icon_file: Path | None = None, notifier_factory: Callable[[], Any] | None = None):
        self.root = root
        self.icon_file = icon_file
        self._factory = notifier_factory or self._desktop_notifier
        self._calls: queue.SimpleQueue[Callable[[], None]] = queue.SimpleQueue()
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever, name="notifications", daemon=True)
        self._thread.start()
        self._notifier: Any = None
        self._after: str | None = root.after(POLL_MS, self._drain)

    @classmethod
    def create(cls, root: tk.Misc, icon_file: Path | None = None) -> Toasts | None:
        """The notifications of this system, or None where they are not supported."""
        if not sys.platform.startswith(SUPPORTED_PLATFORMS):
            return None
        try:
            import desktop_notifier  # noqa: F401
        except ImportError as exc:
            log.info("No desktop notifications: %s", exc)
            return None
        return cls(root, icon_file)

    def _desktop_notifier(self) -> Any:
        from desktop_notifier import DesktopNotifier, Icon

        icon = Icon(path=self.icon_file) if self.icon_file is not None else None
        return DesktopNotifier(app_name=APP_NAME, app_icon=icon)

    def send(self, toast: Toast, on_failed: Callable[[Exception], None]) -> Future[None]:
        """Show ``toast``; if that fails, ``on_failed`` is called in the Tk thread."""
        future = asyncio.run_coroutine_threadsafe(self._send(toast), self._loop)

        def done(f: Future[None]) -> None:
            if f.cancelled():
                return
            if (exc := f.exception()) is not None:
                log.warning("Cannot show a desktop notification: %s", exc)
                self._calls.put(lambda: on_failed(exc))

        future.add_done_callback(done)
        return future

    async def _send(self, toast: Toast) -> None:
        from desktop_notifier import Button

        if self._notifier is None:
            self._notifier = self._factory()
        # E.g. notifications of this app switched off in the Windows settings: the toast would be
        # dropped without a word.
        if not await self._notifier.has_authorisation():
            raise NotificationError("desktop notifications are switched off for this app")
        buttons = [Button(title=label, on_pressed=self._in_tk(callback)) for label, callback in toast.buttons]
        # desktop-notifier never raises when a notification cannot be shown (no notification
        # service, no D-Bus session...): it only logs a warning. It calls on_dispatched, right
        # inside send(), only when the system took the notification, so that is what tells.
        dispatched: list[bool] = []
        await self._notifier.send(
            title=toast.title,
            message=toast.message,
            buttons=buttons,
            on_clicked=self._in_tk(toast.on_clicked) if toast.on_clicked else None,
            on_dispatched=lambda: dispatched.append(True),
        )
        if not dispatched:
            raise NotificationError("the system did not take the notification (see the log above)")

    def _in_tk(self, callback: Callable[[], None]) -> Callable[[], None]:
        return lambda: self._calls.put(callback)

    def _drain(self) -> None:
        while True:
            try:
                call = self._calls.get_nowait()
            except queue.Empty:
                break
            try:
                call()
            except Exception:
                log.exception("Error in a notification callback")
        self._after = self.root.after(POLL_MS, self._drain)

    def close(self) -> None:
        if self._after is not None:
            with contextlib.suppress(tk.TclError):
                self.root.after_cancel(self._after)
            self._after = None
        self._loop.call_soon_threadsafe(self._loop.stop)
