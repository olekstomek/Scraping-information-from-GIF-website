"""Where the app looks for its icons and files, and that it exits promptly."""

import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

tk = pytest.importorskip("tkinter")  # check_gif.app imports tkinter

from check_gif import app as app_module  # noqa: E402
from check_gif import paths  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize("name", ["main.ico", "settings.ico", "check_icon.png"])
def test_icons_are_package_data(name: str) -> None:
    # They must live inside the package, otherwise "pip install ." ships the code without them.
    assert (app_module.resource_dir() / name).is_file()
    assert app_module.resource_dir().is_relative_to(Path(app_module.__file__).resolve().parent)


def test_files_live_in_config_dir_override(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("CHECK_GIF_CONFIG_DIR", str(tmp_path))

    assert paths.settings_path() == tmp_path / "settings.json"
    assert paths.state_path() == tmp_path / "last_seen.json"


def test_default_config_dir_is_the_platform_user_config_dir(monkeypatch, tmp_path: Path) -> None:
    from platformdirs import user_config_dir

    monkeypatch.delenv("CHECK_GIF_CONFIG_DIR")

    assert paths.config_dir() == Path(user_config_dir("Check_GIF", appauthor=False, roaming=True))
    # The old name on purpose: renaming the directory would lose the settings and seen decisions (2.4.0).
    assert paths.config_dir().name == "Check_GIF"
    # Never next to the program, where Windows often forbids writing.
    assert not paths.config_dir().is_relative_to(ROOT)


def test_linux_config_dir_respects_xdg(monkeypatch, tmp_path: Path) -> None:
    if sys.platform != "linux":
        pytest.skip("XDG only applies on Linux")
    monkeypatch.delenv("CHECK_GIF_CONFIG_DIR")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))

    assert paths.config_dir() == tmp_path / "Check_GIF"


class TestLegacySettingsPaths:
    def test_source_checkout(self, monkeypatch, tmp_path: Path) -> None:
        monkeypatch.setattr(sys, "platform", "linux")
        monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))

        assert paths.legacy_settings_paths() == [ROOT / "settings", tmp_path / "config" / "check_gif" / "settings"]

    def test_frozen_executable(self, monkeypatch, tmp_path: Path) -> None:
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        monkeypatch.setattr(sys, "executable", str(tmp_path / "Check_GIF.exe"))
        monkeypatch.setattr(paths, "PROJECT_DIR", tmp_path / "bundle")
        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.setenv("APPDATA", str(tmp_path / "AppData"))

        assert paths.legacy_settings_paths() == [
            tmp_path / "settings",
            tmp_path / "AppData" / "check_gif" / "settings",
        ]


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
