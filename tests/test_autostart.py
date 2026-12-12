"""Autostart backends. The real registry and ~/.config/autostart are never touched."""

import contextlib
import sys
from pathlib import Path

import pytest

from check_gif import autostart
from check_gif.autostart import RUN_KEY, STARTUP_APPROVED_KEY, WindowsAutostart, XdgAutostart, desktop_exec

ROOT = Path(__file__).resolve().parent.parent
COMMAND = [r"C:\Program Files\Check GIF\Check_GIF.exe"]


class FakeWinreg:
    """The part of ``winreg`` that WindowsAutostart uses, backed by a dict."""

    HKEY_CURRENT_USER = "HKCU"
    KEY_SET_VALUE = 2
    REG_SZ = 1
    REG_BINARY = 3

    def __init__(self) -> None:
        self.keys: dict[tuple[str, str], dict[str, tuple[int, str]]] = {}

    @contextlib.contextmanager
    def OpenKey(self, root, sub_key, reserved=0, access=0):  # noqa: N802 - winreg's names
        if (root, sub_key) not in self.keys:
            raise FileNotFoundError(sub_key)
        yield (root, sub_key)

    @contextlib.contextmanager
    def CreateKey(self, root, sub_key):  # noqa: N802
        self.keys.setdefault((root, sub_key), {})
        yield (root, sub_key)

    def QueryValueEx(self, key, name):  # noqa: N802
        try:
            value_type, value = self.keys[key][name]
        except KeyError:
            raise FileNotFoundError(name) from None
        return value, value_type

    def SetValueEx(self, key, name, reserved, value_type, value):  # noqa: N802
        self.keys[key][name] = (value_type, value)

    def DeleteValue(self, key, name):  # noqa: N802
        if name not in self.keys[key]:
            raise FileNotFoundError(name)
        del self.keys[key][name]


class TestWindows:
    def test_enable_writes_quoted_command_to_run_key(self) -> None:
        registry = FakeWinreg()
        entry = WindowsAutostart(registry, COMMAND)

        assert not entry.is_enabled()
        entry.enable()

        assert entry.is_enabled()
        assert registry.keys[("HKCU", RUN_KEY)]["RDG Checker"] == (1, r'"C:\Program Files\Check GIF\Check_GIF.exe"')

    def test_disable_removes_only_our_value(self) -> None:
        registry = FakeWinreg()
        registry.keys[("HKCU", RUN_KEY)] = {"OneDrive": (1, "onedrive.exe")}
        entry = WindowsAutostart(registry, COMMAND)
        entry.enable()

        entry.disable()

        assert not entry.is_enabled()
        assert registry.keys[("HKCU", RUN_KEY)] == {"OneDrive": (1, "onedrive.exe")}

    def test_disable_when_already_off(self) -> None:
        WindowsAutostart(FakeWinreg(), COMMAND).disable()

    def test_entry_removed_by_hand_shows_as_off(self) -> None:
        registry = FakeWinreg()
        entry = WindowsAutostart(registry, COMMAND)
        entry.enable()

        del registry.keys[("HKCU", RUN_KEY)]["RDG Checker"]  # e.g. regedit or another tool

        assert not entry.is_enabled()

    @staticmethod
    def disable_in_task_manager(registry: FakeWinreg, first_byte: int = 0x03) -> None:
        """What Task Manager > Startup apps > Disable does: the Run value stays."""
        approved = registry.keys.setdefault(("HKCU", STARTUP_APPROVED_KEY), {})
        approved["RDG Checker"] = (FakeWinreg.REG_BINARY, bytes([first_byte]) + bytes(11))

    @pytest.mark.parametrize("first_byte", [0x03, 0x07])
    def test_entry_disabled_in_task_manager_shows_as_off(self, first_byte: int) -> None:
        registry = FakeWinreg()
        entry = WindowsAutostart(registry, COMMAND)
        entry.enable()

        self.disable_in_task_manager(registry, first_byte)

        assert not entry.is_enabled()
        assert "RDG Checker" in registry.keys[("HKCU", RUN_KEY)]

    @pytest.mark.parametrize("first_byte", [0x02, 0x06])
    def test_entry_enabled_in_task_manager_shows_as_on(self, first_byte: int) -> None:
        registry = FakeWinreg()
        entry = WindowsAutostart(registry, COMMAND)
        entry.enable()

        self.disable_in_task_manager(registry, first_byte)

        assert entry.is_enabled()

    def test_enable_clears_the_task_manager_switch(self) -> None:
        registry = FakeWinreg()
        entry = WindowsAutostart(registry, COMMAND)
        entry.enable()
        self.disable_in_task_manager(registry)

        entry.enable()

        assert entry.is_enabled()
        assert "RDG Checker" not in registry.keys[("HKCU", STARTUP_APPROVED_KEY)]

    def test_disable_clears_the_task_manager_switch_too(self) -> None:
        registry = FakeWinreg()
        entry = WindowsAutostart(registry, COMMAND)
        entry.enable()
        self.disable_in_task_manager(registry)

        entry.disable()

        assert registry.keys[("HKCU", STARTUP_APPROVED_KEY)] == {}

    def test_entry_of_another_copy_shows_as_off_until_enabled_again(self) -> None:
        registry = FakeWinreg()
        WindowsAutostart(registry, [r"C:\Old place\Check_GIF.exe"]).enable()
        entry = WindowsAutostart(registry, COMMAND)

        assert not entry.is_enabled()
        entry.enable()

        assert entry.is_enabled()
        assert registry.keys[("HKCU", RUN_KEY)]["RDG Checker"][1] == r'"C:\Program Files\Check GIF\Check_GIF.exe"'

    def test_path_case_does_not_matter(self) -> None:
        registry = FakeWinreg()
        WindowsAutostart(registry, [r"c:\program files\check gif\check_gif.exe"]).enable()

        assert WindowsAutostart(registry, COMMAND).is_enabled()

    @pytest.mark.skipif(sys.platform != "win32", reason="the real winreg exists only on Windows")
    def test_fake_matches_the_real_winreg_api(self) -> None:
        import winreg

        for name in ("OpenKey", "CreateKey", "QueryValueEx", "SetValueEx", "DeleteValue", "HKEY_CURRENT_USER"):
            assert hasattr(winreg, name)


class TestXdg:
    def test_enable_creates_desktop_entry(self, tmp_path: Path) -> None:
        entry = XdgAutostart(tmp_path / "autostart", ["/usr/bin/python3", "/home/tomek/Check GIF/script.py"])

        entry.enable()

        content = (tmp_path / "autostart" / "rdg-checker.desktop").read_text(encoding="utf-8")
        assert content.startswith("[Desktop Entry]\nType=Application\nName=RDG Checker\n")
        assert 'Exec=/usr/bin/python3 "/home/tomek/Check GIF/script.py"\n' in content
        assert entry.is_enabled()

    def test_disable_removes_it(self, tmp_path: Path) -> None:
        entry = XdgAutostart(tmp_path, ["/usr/bin/check-gif"])
        entry.enable()

        entry.disable()
        entry.disable()  # already off

        assert not entry.is_enabled()
        assert list(tmp_path.iterdir()) == []

    @pytest.mark.parametrize("line", ["Hidden=true", "X-GNOME-Autostart-enabled=false"])
    def test_entry_switched_off_by_the_desktop_shows_as_off(self, tmp_path: Path, line: str) -> None:
        entry = XdgAutostart(tmp_path, ["/usr/bin/check-gif"])
        entry.enable()
        entry.path.write_text(entry.path.read_text().replace("X-GNOME-Autostart-enabled=true", line))

        assert not entry.is_enabled()

    def test_entry_of_another_copy_shows_as_off_until_enabled_again(self, tmp_path: Path) -> None:
        XdgAutostart(tmp_path, ["/usr/bin/python3", "/old/place/script.py"]).enable()
        entry = XdgAutostart(tmp_path, ["/usr/bin/python3", "/new/place/script.py"])

        assert not entry.is_enabled()
        entry.enable()

        assert entry.is_enabled()
        assert "Exec=/usr/bin/python3 /new/place/script.py\n" in entry.path.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        (["/usr/bin/python3", "/opt/app/script.py"], "/usr/bin/python3 /opt/app/script.py"),
        (["/usr/bin/python3", "/opt/my app/script.py"], '/usr/bin/python3 "/opt/my app/script.py"'),
        (["/opt/100%/run"], '"/opt/100%%/run"'),
        (["/opt/$HOME/run"], '"/opt/\\\\$HOME/run"'),
        (['/opt/a"b/run'], '"/opt/a\\\\"b/run"'),
    ],
)
def test_desktop_exec_quoting(command: list[str], expected: str) -> None:
    assert desktop_exec(command) == expected


class TestLaunchCommand:
    def test_source_checkout_runs_script(self) -> None:
        command = autostart.launch_command()

        assert command[-1] == str(ROOT / "script.py")
        assert Path(command[0]).name.lower().startswith("python")

    def test_pip_install_runs_module(self, monkeypatch, tmp_path: Path) -> None:
        monkeypatch.setattr(autostart, "PROJECT_DIR", tmp_path)

        assert autostart.launch_command()[1:] == ["-m", "check_gif"]

    def test_frozen_executable_runs_itself(self, monkeypatch, tmp_path: Path) -> None:
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        monkeypatch.setattr(sys, "executable", str(tmp_path / "Check_GIF.exe"))

        assert autostart.launch_command() == [str(tmp_path / "Check_GIF.exe")]

    @pytest.mark.skipif(sys.platform == "win32", reason="venvs on Windows copy python.exe, no symlink")
    def test_virtual_environment_python_is_kept(self, monkeypatch, tmp_path: Path) -> None:
        """A venv's bin/python is a symlink to the base interpreter, which does not see the
        venv's packages: resolving it would make the autostart entry fail on import."""
        venv_python = tmp_path / "venv" / "bin" / "python"
        venv_python.parent.mkdir(parents=True)
        venv_python.symlink_to(sys.executable)
        monkeypatch.setattr(sys, "executable", str(venv_python))

        assert autostart.launch_command()[0] == str(venv_python)


def test_system_autostart_per_platform(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setattr(sys, "platform", "linux")
    linux = autostart.system_autostart()
    assert isinstance(linux, XdgAutostart)
    assert linux.path == tmp_path / "autostart" / "rdg-checker.desktop"

    monkeypatch.setattr(sys, "platform", "darwin")
    assert autostart.system_autostart() is None


class TestMinimizedFlag:
    """The entry starts the program in the tray; entries of older versions still count as on."""

    NEW = [*COMMAND, autostart.MINIMIZED_FLAG]

    def test_windows_entry_without_the_flag_counts_as_on_and_is_upgraded(self) -> None:
        registry = FakeWinreg()
        WindowsAutostart(registry, COMMAND).enable()
        entry = WindowsAutostart(registry, self.NEW, (COMMAND,))

        assert entry.is_enabled()
        entry.upgrade()

        assert registry.keys[("HKCU", RUN_KEY)]["RDG Checker"][1].endswith(" --minimized")
        assert entry.is_enabled()

    def test_windows_upgrade_leaves_a_disabled_or_missing_entry_alone(self) -> None:
        registry = FakeWinreg()
        entry = WindowsAutostart(registry, self.NEW, (COMMAND,))
        entry.upgrade()
        assert ("HKCU", RUN_KEY) not in registry.keys

        WindowsAutostart(registry, COMMAND).enable()
        with registry.CreateKey("HKCU", STARTUP_APPROVED_KEY) as key:
            registry.SetValueEx(key, "RDG Checker", 0, registry.REG_BINARY, b"\x03" + bytes(11))
        entry.upgrade()

        assert registry.keys[("HKCU", RUN_KEY)]["RDG Checker"][1] == WindowsAutostart(registry, COMMAND).command
        assert not entry.is_enabled()

    def test_xdg_entry_without_the_flag_counts_as_on_and_is_upgraded(self, tmp_path: Path) -> None:
        XdgAutostart(tmp_path, COMMAND).enable()
        entry = XdgAutostart(tmp_path, self.NEW, (COMMAND,))

        assert entry.is_enabled()
        entry.upgrade()

        assert f"Exec={desktop_exec(self.NEW)}\n" in entry.path.read_text(encoding="utf-8")

    def test_xdg_upgrade_leaves_a_switched_off_entry_alone(self, tmp_path: Path) -> None:
        XdgAutostart(tmp_path, COMMAND).enable()
        path = tmp_path / "rdg-checker.desktop"
        path.write_text(path.read_text(encoding="utf-8") + "Hidden=true\n", encoding="utf-8")
        before = path.read_text(encoding="utf-8")

        XdgAutostart(tmp_path, self.NEW, (COMMAND,)).upgrade()

        assert path.read_text(encoding="utf-8") == before

    def test_system_autostart_starts_minimized(self, monkeypatch, tmp_path: Path) -> None:
        monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
        monkeypatch.setattr(sys, "platform", "linux")

        entry = autostart.system_autostart()

        assert entry.command == [*autostart.launch_command(), "--minimized"]
        assert entry.legacy_commands == (autostart.launch_command(),)


class TestRenamedFromCheckGif:
    """Entries written before 2.4.0 under the old name Check_GIF."""

    NEW = [*COMMAND, autostart.MINIMIZED_FLAG]

    @staticmethod
    def old_windows_entry(registry: FakeWinreg, command: list[str] = COMMAND) -> None:
        with registry.CreateKey("HKCU", RUN_KEY) as key:
            registry.SetValueEx(key, "Check_GIF", 0, registry.REG_SZ, WindowsAutostart(registry, command).command)

    @staticmethod
    def old_xdg_entry(directory: Path, command: list[str] = COMMAND, extra: str = "") -> Path:
        path = directory / "check_gif.desktop"
        path.write_text(
            f"[Desktop Entry]\nType=Application\nName=Check_GIF\nExec={desktop_exec(command)}\n{extra}",
            encoding="utf-8",
        )
        return path

    def test_windows_old_entry_counts_as_on_and_is_moved_to_the_new_name(self) -> None:
        registry = FakeWinreg()
        registry.keys[("HKCU", RUN_KEY)] = {"OneDrive": (1, "onedrive.exe")}
        self.old_windows_entry(registry)
        entry = WindowsAutostart(registry, self.NEW, (COMMAND,))

        assert entry.is_enabled()
        entry.upgrade()

        assert registry.keys[("HKCU", RUN_KEY)] == {
            "OneDrive": (1, "onedrive.exe"),
            "RDG Checker": (registry.REG_SZ, entry.command),
        }
        assert entry.is_enabled()

    def test_windows_old_entry_switched_off_in_task_manager_is_left_alone(self) -> None:
        registry = FakeWinreg()
        self.old_windows_entry(registry)
        with registry.CreateKey("HKCU", STARTUP_APPROVED_KEY) as key:
            registry.SetValueEx(key, "Check_GIF", 0, registry.REG_BINARY, b"\x03" + bytes(11))
        entry = WindowsAutostart(registry, self.NEW, (COMMAND,))

        assert not entry.is_enabled()
        entry.upgrade()

        assert set(registry.keys[("HKCU", RUN_KEY)]) == {"Check_GIF"}
        assert not entry.is_enabled()

    @pytest.mark.parametrize("old_command", [COMMAND, [r"C:\Old place\Check_GIF.exe"]])
    def test_windows_enable_and_disable_remove_the_old_entry(self, old_command: list[str]) -> None:
        """Otherwise the program would start twice (or an old copy would start too)."""
        registry = FakeWinreg()
        self.old_windows_entry(registry, old_command)
        with registry.CreateKey("HKCU", STARTUP_APPROVED_KEY) as key:
            registry.SetValueEx(key, "Check_GIF", 0, registry.REG_BINARY, b"\x03" + bytes(11))
        entry = WindowsAutostart(registry, self.NEW, (COMMAND,))

        entry.enable()
        assert set(registry.keys[("HKCU", RUN_KEY)]) == {"RDG Checker"}
        assert registry.keys[("HKCU", STARTUP_APPROVED_KEY)] == {}
        assert entry.is_enabled()

        self.old_windows_entry(registry, old_command)
        entry.disable()
        assert registry.keys[("HKCU", RUN_KEY)] == {}
        assert not entry.is_enabled()

    def test_xdg_old_entry_counts_as_on_and_is_moved_to_the_new_file(self, tmp_path: Path) -> None:
        old = self.old_xdg_entry(tmp_path)
        entry = XdgAutostart(tmp_path, self.NEW, (COMMAND,))

        assert entry.is_enabled()
        entry.upgrade()

        assert not old.exists()
        content = (tmp_path / "rdg-checker.desktop").read_text(encoding="utf-8")
        assert "Name=RDG Checker\n" in content
        assert f"Exec={desktop_exec(self.NEW)}\n" in content
        assert entry.is_enabled()

    def test_xdg_switched_off_old_entry_is_left_alone(self, tmp_path: Path) -> None:
        old = self.old_xdg_entry(tmp_path, extra="Hidden=true\n")
        before = old.read_text(encoding="utf-8")
        entry = XdgAutostart(tmp_path, self.NEW, (COMMAND,))

        assert not entry.is_enabled()
        entry.upgrade()

        assert old.read_text(encoding="utf-8") == before
        assert not (tmp_path / "rdg-checker.desktop").exists()

    def test_xdg_enable_and_disable_remove_the_old_file(self, tmp_path: Path) -> None:
        old = self.old_xdg_entry(tmp_path, ["/old/place/check-gif"])
        entry = XdgAutostart(tmp_path, self.NEW, (COMMAND,))

        entry.enable()
        assert not old.exists()
        assert entry.is_enabled()

        self.old_xdg_entry(tmp_path)
        entry.disable()
        assert sorted(p.name for p in tmp_path.iterdir()) == []
        assert not entry.is_enabled()
