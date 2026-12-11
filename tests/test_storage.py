import os
from pathlib import Path

import pytest

from check_gif.storage import atomic_write_text


def test_writes_and_creates_directories(tmp_path: Path) -> None:
    path = tmp_path / "a" / "b" / "file.json"

    atomic_write_text(path, "zażółć\n")

    assert path.read_text(encoding="utf-8") == "zażółć\n"


def test_failure_keeps_old_content_and_leaves_no_temp_file(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "settings.json"
    path.write_text("old", encoding="utf-8")

    def crash(*_: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", crash)
    with pytest.raises(OSError, match="disk full"):
        atomic_write_text(path, "new")

    assert path.read_text(encoding="utf-8") == "old"
    assert [p.name for p in tmp_path.iterdir()] == ["settings.json"]


def test_replaces_existing_file(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    path.write_text("old", encoding="utf-8")

    atomic_write_text(path, "new")

    assert path.read_text(encoding="utf-8") == "new"
