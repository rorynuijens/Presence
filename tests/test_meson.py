"""
test_meson.py — meson installs what is in src/, and nothing else.

A pip install finds a new module by itself and meson does not, so one left
out of meson.build ships an app that will not start.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
BUILD = (ROOT / "meson.build").read_text(encoding="utf-8")


def _block(opening: str, closing: str) -> str:
    return BUILD.split(f"\n{opening}\n", 1)[1].split(f"\n{closing}\n", 1)[0]


def test_every_module_is_listed():
    listed = {
        f"{package}/{module}"
        for package, modules in re.findall(
            r"^  '([\w/]+)': \[\n(.*?)^  \]", _block("sources = {", "}") + "\n",
            re.DOTALL | re.MULTILINE)
        for module in re.findall(r"'([\w.]+)'", modules)
    }
    there = {path.relative_to(SRC).as_posix()
             for path in (SRC / "presence").rglob("*.py")}
    assert listed == there


def test_every_blueprint_is_listed():
    listed = set(re.findall(r"'([\w-]+)'", _block("ui_names = [", "]")))
    there = {path.stem for path in (SRC / "presence" / "ui").glob("*.blp")}
    assert listed == there


def test_every_file_of_the_city_themes_is_listed():
    listed = {
        f"{theme}/{name}"
        for theme, fonts in re.findall(
            r"^  '([\w-]+)': \[\n(.*?)^  \]", _block("city_themes = {", "}") + "\n",
            re.DOTALL | re.MULTILINE)
        for name in ["theme.json", "theme.css", "LICENSE.txt",
                     *(f"fonts/{font}" for font in re.findall(r"'([\w.-]+)'", fonts))]
    }
    folder = SRC / "presence" / "city_themes"
    there = {path.relative_to(folder).as_posix()
             for path in folder.rglob("*") if path.is_file()}
    assert listed == there


def test_nothing_is_installed_by_searching_for_it():
    assert "'find'" not in BUILD
    assert "install_subdir" not in BUILD
