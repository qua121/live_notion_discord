"""pip install . で起動に必要なものがそろうことを確かめるテスト"""

from pathlib import Path

import pytest

tomllib = pytest.importorskip("tomllib")  # Python 3.11 以上

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def pyproject():
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def test_dependencies_match_requirements(pyproject):
    requirements = (ROOT / "requirements.txt").read_text(encoding="utf-8").split()
    assert sorted(pyproject["project"]["dependencies"]) == sorted(requirements)


def test_command_module_is_packaged(pyproject):
    module, _ = pyproject["project"]["scripts"]["youtube-monitor"].split(":")
    assert module in pyproject["tool"]["setuptools"].get("py-modules", [])


def test_all_packages_are_listed(pyproject):
    packages = {
        ".".join(init.parent.relative_to(ROOT).parts)
        for top in ("domain", "application", "infrastructure", "presentation", "config")
        for init in (ROOT / top).rglob("__init__.py")
    }
    assert set(pyproject["tool"]["setuptools"]["packages"]) == packages
