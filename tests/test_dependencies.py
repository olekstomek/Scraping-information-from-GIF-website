"""requirements.txt (exact, tested pins) must stay within the ranges declared in pyproject.toml."""

import re
import tomllib
from pathlib import Path

import pytest
from packaging.requirements import Requirement

import check_gif

ROOT = Path(__file__).resolve().parent.parent


def pins(file: str) -> dict[str, str]:
    result = {}
    for line in (ROOT / file).read_text(encoding="utf-8").splitlines():
        line = line.split("#")[0].strip()
        if line and not line.startswith("-"):
            name, version = line.split("==")
            result[name.lower()] = version
    return result


def declared() -> list[Requirement]:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    return [Requirement(r) for r in project["dependencies"] + project["optional-dependencies"]["dev"]]


@pytest.mark.parametrize("requirement", declared(), ids=str)
def test_pinned_version_satisfies_pyproject_range(requirement: Requirement) -> None:
    pinned = pins("requirements.txt") | pins("requirements-dev.txt")

    assert requirement.name.lower() in pinned, f"{requirement.name} is not pinned in requirements*.txt"
    assert requirement.specifier.contains(pinned[requirement.name.lower()])


def test_every_pin_is_declared_in_pyproject() -> None:
    names = {r.name.lower() for r in declared()}

    assert set(pins("requirements.txt") | pins("requirements-dev.txt")) <= names


def test_version_has_one_source() -> None:
    # pyproject.toml takes the version from check_gif.__version__ (shown in the About window),
    # so a release bumps it in one place.
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert "version" not in pyproject["project"]
    assert "version" in pyproject["project"]["dynamic"]
    assert pyproject["tool"]["setuptools"]["dynamic"]["version"] == {"attr": "check_gif.__version__"}
    assert re.fullmatch(r"\d+\.\d+\.\d+", check_gif.__version__)
