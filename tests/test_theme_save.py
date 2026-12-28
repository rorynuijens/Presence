"""
test_theme_save.py — Saving an edited theme keeps everything it had (#19, #19a).

An edit used to write theme.json, theme.css and the fonts the editor listed
into a fresh folder and then replace the theme's whole folder with it.  So a
theme lost its pictures, any file the editor does not know about and any
theme.json key it does not write — and its fonts too, when it had no
theme.css, because the editor only looked for fonts next to that file.  And
a theme whose identifier was changed was installed again beside itself.

The library half runs without GTK; the editor half drives the real dialog.
"""

import json
from pathlib import Path

import pytest

from presence.slides import theme_loader
from presence.slides.theme_install import save_theme, stage_theme, theme_fonts
from presence.slides.theme_loader import load_theme_from_dir

FONT = b"wOF2-not-really-a-font"


def _theme_folder(root: Path, slug: str = "harbour", *, css: str | None = None,
                  fonts=("Harbour-Regular.woff2",), extra=True) -> Path:
    """An installed theme the way an author might have left it."""
    d = root / slug
    d.mkdir(parents=True)
    (d / "theme.json").write_text(json.dumps({
        "name": "Harbour", "slug": slug, "bg": "#ffffff", "fg": "#102030",
        "accent": "#0a3d62", "x_author_note": "keep me",
    }))
    if css is not None:
        (d / "theme.css").write_text(css)
    if fonts:
        (d / "fonts").mkdir()
        for name in fonts:
            (d / "fonts" / name).write_bytes(FONT)
    if extra:
        (d / "assets").mkdir()
        (d / "assets" / "wave.png").write_bytes(b"png")
        (d / "LICENCE").write_text("CC-BY")
    return d


def _edit(theme, **changes) -> dict:
    data = {"name": theme.name, "slug": theme.slug, "bg": theme.bg,
            "fg": theme.fg, "accent": theme.accent}
    data.update(changes)
    return data


@pytest.fixture
def themes_dir(tmp_path, monkeypatch):
    d = tmp_path / "data" / "themes"
    d.mkdir(parents=True)
    monkeypatch.setattr(theme_loader, "user_themes_dir", lambda: d)
    return d


# ── The library ──────────────────────────────────────────────────────────────

def test_a_theme_knows_its_folder_and_its_fonts_without_a_stylesheet(themes_dir):
    folder = _theme_folder(themes_dir)                 # no theme.css
    theme = load_theme_from_dir(folder)
    assert Path(theme.source_dir) == folder.resolve()
    assert theme.custom_css_path == ""
    assert [f.name for f in theme_fonts(theme)] == ["Harbour-Regular.woff2"]


def test_an_edit_keeps_everything_the_editor_did_not_touch(themes_dir):
    folder = _theme_folder(themes_dir)
    theme = load_theme_from_dir(folder)

    saved = save_theme(_edit(theme, accent="#c0392b"), "", theme_fonts(theme),
                       edited=theme)

    assert saved.accent == "#c0392b"
    assert (folder / "assets" / "wave.png").read_bytes() == b"png"
    assert (folder / "LICENCE").read_text() == "CC-BY"
    assert (folder / "fonts" / "Harbour-Regular.woff2").read_bytes() == FONT
    data = json.loads((folder / "theme.json").read_text())
    assert data["x_author_note"] == "keep me"
    assert sorted(p.name for p in themes_dir.iterdir()) == ["harbour"]


def test_renaming_a_theme_replaces_it_rather_than_adding_a_second(themes_dir):
    folder = _theme_folder(themes_dir)
    theme = load_theme_from_dir(folder)

    saved = save_theme(_edit(theme, slug="harbour-night", name="Harbour Night"),
                       "", theme_fonts(theme), edited=theme)

    assert saved.slug == "harbour-night"
    assert sorted(p.name for p in themes_dir.iterdir()) == ["harbour"]
    assert load_theme_from_dir(folder).slug == "harbour-night"
    assert (folder / "assets" / "wave.png").exists()


def test_a_font_removed_in_the_editor_is_removed_and_one_added_is_added(
        themes_dir, tmp_path):
    folder = _theme_folder(themes_dir,
                           fonts=("Harbour-Regular.woff2", "Harbour-Bold.woff2"))
    theme = load_theme_from_dir(folder)
    new_font = tmp_path / "Tide-Italic.ttf"
    new_font.write_bytes(FONT)
    keep = [f for f in theme_fonts(theme) if f.name == "Harbour-Bold.woff2"]

    save_theme(_edit(theme), "", keep + [new_font], edited=theme)

    assert sorted(p.name for p in (folder / "fonts").iterdir()) == \
        ["Harbour-Bold.woff2", "Tide-Italic.ttf"]


def test_clearing_the_stylesheet_removes_it(themes_dir):
    folder = _theme_folder(themes_dir, css="h1 { color: red }")
    theme = load_theme_from_dir(folder)
    save_theme(_edit(theme), "   ", theme_fonts(theme), edited=theme)
    assert not (folder / "theme.css").exists()
    save_theme(_edit(theme), "h2 {}", theme_fonts(theme),
               edited=load_theme_from_dir(folder))
    assert (folder / "theme.css").read_text() == "h2 {}"


def test_a_copy_of_a_theme_gets_its_own_folder_and_the_original_stays(themes_dir):
    folder = _theme_folder(themes_dir)
    original = load_theme_from_dir(folder)
    # The editor's fork: the same folder behind it, a new identifier.
    import dataclasses
    fork = dataclasses.replace(original, slug="harbour-copy",
                               name="Harbour (copy)")

    saved = save_theme(_edit(fork), "", theme_fonts(fork), edited=fork)

    assert saved.slug == "harbour-copy"
    assert load_theme_from_dir(folder).slug == "harbour"
    copy = Path(saved.source_dir)
    assert copy != folder.resolve()
    assert (copy / "assets" / "wave.png").exists()
    assert (copy / "fonts" / "Harbour-Regular.woff2").exists()


def test_editing_a_theme_from_elsewhere_installs_a_copy_and_leaves_it_alone(
        themes_dir, tmp_path):
    # A theme carried in a deck's theme/ folder, or a system theme.
    elsewhere = _theme_folder(tmp_path / "deck" / "theme")
    theme = load_theme_from_dir(elsewhere)

    saved = save_theme(_edit(theme, accent="#000000"), "", theme_fonts(theme),
                       edited=theme)

    assert json.loads((elsewhere / "theme.json").read_text())["accent"] == "#0a3d62"
    installed = Path(saved.source_dir)
    assert installed.parent == themes_dir.resolve()
    assert (installed / "assets" / "wave.png").exists()


def test_a_new_theme_is_installed_from_nothing(themes_dir):
    saved = save_theme({"name": "Fresh", "slug": "fresh", "bg": "#ffffff",
                        "fg": "#000000", "accent": "#0a3d62"}, "", [])
    assert saved.slug == "fresh"
    assert sorted(p.name for p in Path(saved.source_dir).iterdir()) == \
        ["theme.json"]


def test_staging_writes_into_a_new_folder_only(tmp_path):
    dest = tmp_path / "out"
    stage_theme(dest, {"name": "A", "slug": "a"}, "", [])
    with pytest.raises(FileExistsError):
        stage_theme(dest, {"name": "A", "slug": "a"}, "", [])


# ── The editor ───────────────────────────────────────────────────────────────

def test_the_editor_lists_a_themes_fonts_when_it_has_no_stylesheet(gtk, themes_dir):
    from presence.theme_editor import ThemeEditor
    theme = load_theme_from_dir(_theme_folder(themes_dir))
    parent = gtk.Window()
    win = ThemeEditor(parent, existing_theme=theme)
    try:
        assert [f.name for f in win._bundled.files] == ["Harbour-Regular.woff2"]
    finally:
        win._on_destroy()
        parent.destroy()


def test_saving_from_the_editor_keeps_the_themes_folder(gtk, themes_dir,
                                                        monkeypatch):
    from presence.theme_editor import ThemeEditor
    folder = _theme_folder(themes_dir)
    theme = load_theme_from_dir(folder)
    monkeypatch.setattr("presence.theme_editor.form.load_all_themes",
                        lambda: {"harbour": theme})
    parent = gtk.Window()
    win = ThemeEditor(parent, existing_theme=theme)
    try:
        win._name_row.set_text("Harbour Two")
        win._on_install()
    finally:
        win._on_destroy()
        parent.destroy()
    assert sorted(p.name for p in themes_dir.iterdir()) == ["harbour"]
    assert load_theme_from_dir(folder).name == "Harbour Two"
    assert (folder / "assets" / "wave.png").exists()
    assert (folder / "fonts" / "Harbour-Regular.woff2").exists()


def test_a_file_chooser_is_held_while_it_is_open(gtk, monkeypatch):
    """
    A Gtk.FileDialog answered through a callback is collected while it is
    open unless something holds it (#19a).
    """
    from gi.repository import Gtk
    from presence import file_dialogs
    from presence.theme_editor import ThemeEditor
    opened = []
    monkeypatch.setattr(file_dialogs, "_open", held := set())
    monkeypatch.setattr(Gtk.FileDialog, "open",
                        lambda self, *a: opened.append((self, a[-1])))
    monkeypatch.setattr(Gtk.FileDialog, "save",
                        lambda self, *a: opened.append((self, a[-1])))
    parent = gtk.Window()
    win = ThemeEditor(parent)
    try:
        win._bundled.ask()
        win._on_export_zip()
        assert held == {dialog for dialog, _answer in opened} and len(held) == 2
        for dialog, answer in opened:
            with pytest.raises(TypeError):      # no result to finish with
                answer(dialog, None)
        assert held == set()
    finally:
        win._on_destroy()
        parent.destroy()
