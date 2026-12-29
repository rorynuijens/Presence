"""
test_themes_come_and_go.py — Installing a theme from anywhere, and removing it.

*  A folder installs like a zip, and the wrong folder is refused before it is
   copied.
*  A theme is removed whole or not at all.
*  A stylesheet that is not UTF-8 is read as a deck is, and one that cannot be
   read is not lost.
*  A theme never takes the place of a built-in one.
"""

import json
import os
from pathlib import Path

import pytest

from presence.slides import limits, theme_loader
from presence.slides.css import own_css
from presence.slides.theme_install import install_theme, uninstall_theme
from presence.slides.theme_loader import load_all_themes, load_theme_from_dir
from presence.slides.themes import BUILTIN_THEMES

not_root = pytest.mark.skipif(os.geteuid() == 0, reason="root may write anywhere")


@pytest.fixture
def themes_dir(tmp_path, monkeypatch):
    folder = tmp_path / "data" / "themes"
    folder.mkdir(parents=True)
    monkeypatch.setattr(theme_loader, "user_themes_dir", lambda: folder)
    monkeypatch.setattr(theme_loader, "_flatpak_host_themes_dir", lambda: None)
    theme_loader.invalidate_theme_cache()
    yield folder
    theme_loader.invalidate_theme_cache()


def _package(folder: Path, css: bytes = b"h1 { color: red }", **data) -> Path:
    folder.mkdir(parents=True)
    (folder / "theme.json").write_text(json.dumps({"name": "Harbour", **data}))
    (folder / "theme.css").write_bytes(css)
    (folder / "fonts").mkdir()
    (folder / "fonts" / "OFL.txt").write_text("a licence")
    return folder


def _beside(themes_dir) -> list[str]:
    return [p.name for p in themes_dir.parent.iterdir() if p != themes_dir]


# ── From a folder (I52) ──────────────────────────────────────────────────────

def test_a_folder_is_installed_without_its_history(themes_dir, tmp_path):
    source = _package(tmp_path / "Harbour")
    (source / ".git").mkdir()
    (source / ".git" / "big").write_bytes(b"x")
    theme = install_theme(source)
    installed = Path(theme.source_dir)
    assert theme.slug == "harbour" and installed.parent == themes_dir.resolve()
    assert (installed / "fonts" / "OFL.txt").exists()
    assert not (installed / ".git").exists()


def test_the_wrong_folder_is_refused_before_it_is_copied(themes_dir, tmp_path,
                                                         monkeypatch):
    documents = tmp_path / "Documents"
    documents.mkdir()
    copied = []
    monkeypatch.setattr("shutil.copytree", lambda *a, **k: copied.append(a))
    with pytest.raises(ValueError, match="no theme.json in it"):
        install_theme(documents)
    _package(tmp_path / "Loop")
    (tmp_path / "Loop" / "again").symlink_to(tmp_path / "Loop")
    monkeypatch.setattr(limits, "THEME", limits.Unpacked(10_000, 30))
    with pytest.raises(ValueError, match="too big"):
        install_theme(tmp_path / "Loop")
    assert copied == [] and _beside(themes_dir) == []


@pytest.fixture
def page(gtk, themes_dir, monkeypatch):
    import presence.theme_manager_ui as tmu

    class NowThread:
        def __init__(self, target, daemon=None):
            self.start = target

    monkeypatch.setattr(tmu.threading, "Thread", NowThread)
    monkeypatch.setattr(tmu.GLib, "idle_add", lambda fn, *a: fn(*a))
    window = gtk.Window()
    window.said = []
    window.show_toast = lambda text, **_k: window.said.append(text)
    monkeypatch.setattr(tmu, "say_failed",
                        lambda _over, _heading, why: window.said.append(why))
    made = tmu.ThemesPage(window, "16:9")
    made.test_window = window
    yield made
    window.destroy()


def test_folders_and_zips_can_be_dropped_on_the_page(page, themes_dir, tmp_path):
    from types import SimpleNamespace
    from gi.repository import Gio
    one = _package(tmp_path / "One", slug="one", name="One")
    note = tmp_path / "note.txt"
    note.write_text("hello")
    dropped = SimpleNamespace(get_files=lambda: [
        Gio.File.new_for_path(str(p)) for p in (one, note)])
    assert page._on_drop(None, dropped, 0, 0)
    assert page.test_window.said == [
        "Theme “One” installed", "“note.txt” is not a folder or a .zip file"]
    assert "One" in [row.get_title() for row in page._rows]


# ── Removing (#83) ───────────────────────────────────────────────────────────

def test_removing_leaves_nothing_behind(themes_dir):
    _package(themes_dir / "Harbour")
    uninstall_theme("harbour")
    assert list(themes_dir.iterdir()) == [] and _beside(themes_dir) == []


@not_root
def test_a_theme_whose_folder_is_locked_stays_whole(themes_dir):
    folder = _package(themes_dir / "Harbour")
    before = sorted(folder.rglob("*"))
    folder.chmod(0o555)
    try:
        with pytest.raises(OSError, match="“Harbour” is still installed"):
            uninstall_theme("harbour")
        assert sorted(folder.rglob("*")) == before
        assert "harbour" in load_all_themes() and _beside(themes_dir) == []
    finally:
        folder.chmod(0o755)


@not_root
def test_a_locked_folder_inside_a_theme_goes_with_it(themes_dir):
    folder = _package(themes_dir / "Harbour")
    (folder / "fonts").chmod(0o555)
    uninstall_theme("harbour")
    assert not folder.exists() and _beside(themes_dir) == []


def test_removing_a_linked_theme_leaves_what_it_links_to(themes_dir, tmp_path):
    source = _package(tmp_path / "mine")
    (themes_dir / "mine").symlink_to(source)
    uninstall_theme("harbour")
    assert list(themes_dir.iterdir()) == [] and (source / "theme.json").exists()


# ── A stylesheet from an older editor (#84) ──────────────────────────────────

def test_a_stylesheet_that_is_not_utf8_is_read_as_a_deck_is(themes_dir):
    from presence.theme_editor.form import load_custom_css
    css = "/* café */ h1 { color: red }"
    folder = _package(themes_dir / "Harbour", css.encode("latin-1"))
    theme = load_theme_from_dir(folder)
    assert load_custom_css(theme) == css
    assert own_css(theme) == css                # and a deck keeps its look


def test_a_stylesheet_that_cannot_be_read_is_not_lost(page, themes_dir):
    folder = _package(themes_dir / "Harbour", b"\0\1\2")
    theme = load_theme_from_dir(folder)
    assert own_css(theme) == ""
    page.edit(theme)                            # opened, saving would delete it
    assert page.test_window.said == ["this is not a text file"]
    assert (folder / "theme.css").read_bytes() == b"\0\1\2"


# ── The names of the built-in themes (#85) ───────────────────────────────────

def test_a_theme_called_light_does_not_replace_light(themes_dir, tmp_path):
    source = _package(tmp_path / "light", name="Light", accent="#ff00ff")
    theme = install_theme(source)
    assert (theme.slug, theme.name) == ("light-2", "Light 2")
    themes = load_all_themes()
    assert themes["light"] == BUILTIN_THEMES["light"]
    assert themes["light-2"].accent == "#ff00ff"
    uninstall_theme("light-2")
    assert "light-2" not in load_all_themes()


def test_one_that_was_installed_before_gives_light_back(themes_dir):
    _package(themes_dir / "light", slug="light", name="My light")
    themes = load_all_themes()
    assert themes["light"] == BUILTIN_THEMES["light"]
    assert themes["light-2"].name == "My light"
