"""Where the app looks for its icons and settings, and that it exits promptly."""

import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

tk = pytest.importorskip("tkinter")  # check_gif.app imports tkinter

from check_gif import app as app_module  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize("name", ["main.ico", "settings.ico", "check_icon.png"])
def test_icons_are_package_data(name: str) -> None:
    # They must live inside the package, otherwise "pip install ." ships the code without them.
    assert (app_module.resource_dir() / name).is_file()
    assert app_module.resource_dir().is_relative_to(Path(app_module.__file__).resolve().parent)


def test_source_checkout_keeps_settings_next_to_script() -> None:
    assert app_module.settings_path() == ROOT / "settings"


def test_installed_package_uses_user_config_dir(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(app_module, "PROJECT_DIR", tmp_path / "site-packages")
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))

    assert app_module.settings_path() == tmp_path / "config" / "check_gif" / "settings"


def test_installed_package_on_windows_uses_appdata(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(app_module, "PROJECT_DIR", tmp_path / "site-packages")
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("APPDATA", str(tmp_path / "AppData"))

    assert app_module.settings_path() == tmp_path / "AppData" / "check_gif" / "settings"


def test_run_in_daemon_thread_returns_result_and_exception() -> None:
    assert app_module.run_in_daemon_thread(sum, [1, 2]).result(timeout=5) == 3
    with pytest.raises(ZeroDivisionError):
        app_module.run_in_daemon_thread(lambda: 1 / 0).result(timeout=5)


def test_pending_check_does_not_keep_process_alive() -> None:
    # Closing the window during a slow request used to keep the process running
    # until the HTTP timeout expired (ThreadPoolExecutor joins its workers at exit).
    code = textwrap.dedent(
        """
        import time
        from check_gif.app import run_in_daemon_thread
        run_in_daemon_thread(time.sleep, 30)
        """
    )
    started = time.monotonic()
    subprocess.run([sys.executable, "-c", code], cwd=ROOT, check=True, timeout=20)
    assert time.monotonic() - started < 10
