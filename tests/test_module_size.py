"""
test_module_size.py — No module grows back into a file nobody can hold.

The interface was once in five files of one to three thousand lines.  This
holds every module to a length that can be read in one go, and every package
to the list meson installs from: a pip install finds a new package by itself
and meson does not, so forgetting one ships an app that will not start.
"""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
MAX_LINES = 600

MODULES = sorted((SRC / "presence").rglob("*.py"))


@pytest.mark.parametrize("path", MODULES,
                         ids=lambda path: str(path.relative_to(SRC)))
def test_a_module_can_be_read_in_one_go(path):
    lines = len(path.read_text(encoding="utf-8").splitlines())
    assert lines <= MAX_LINES, (
        f"{path.relative_to(SRC)} is {lines} lines long.  Split it by what "
        f"its parts are about rather than raising the limit.")


def test_meson_installs_every_package():
    build = (ROOT / "meson.build").read_text(encoding="utf-8")
    listed = build.split("packages = [", 1)[1].split("]", 1)[0]
    packages = {path.parent.relative_to(SRC).as_posix()
                for path in MODULES if path.name == "__init__.py"}
    assert {entry.strip(" '\n") for entry in listed.split(",")} - {""} == packages
