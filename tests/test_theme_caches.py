"""
test_theme_caches.py — A theme edited on disk is never drawn as it was (#20).

Three caches stood between a theme's files and what the app drew with them,
and each was keyed on something an edit does not change:

- the installed-theme list, on the themes folder's modification time, which
  rewriting a file *inside* a theme folder leaves alone;
- the converter's stylesheet, on the theme's *name* and the logo's and
  stylesheet's paths;
- the chooser's preview pictures, one per slug, fresh as long as they were
  newer than theme.css — so a colour changed in theme.json, a theme with no
  theme.css at all, or a different slide shape got the old picture.

Each is now keyed on what the files hold.
"""

import json
import os
from pathlib import Path

import pytest

from presence.slides import theme_loader
from presence.slides.theme_loader import (load_all_themes, theme_fingerprint,
                                          load_theme_from_dir)


def _write_theme(folder: Path, accent: str, css: str | None = None) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "theme.json").write_text(json.dumps(
        {"name": "Harbour", "slug": "harbour", "bg": "#ffffff",
         "fg": "#102030", "accent": accent}))
    if css is not None:
        (folder / "theme.css").write_text(css)


def _bump(path: Path) -> None:
    """Make sure *path* reads as changed, however coarse the clock."""
    st = path.stat()
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))


@pytest.fixture
def themes_dir(alone, tmp_path, monkeypatch):
    d = tmp_path / "themes"
    d.mkdir()
    monkeypatch.setattr(theme_loader, "user_themes_dir", lambda: d)
    monkeypatch.setattr(theme_loader, "_flatpak_host_themes_dir", lambda: None)
    theme_loader.invalidate_theme_cache()
    yield d
    theme_loader.invalidate_theme_cache()


# ── The installed-theme list ─────────────────────────────────────────────────

def test_a_colour_changed_inside_a_theme_folder_reaches_the_theme_list(themes_dir):
    folder = themes_dir / "harbour"
    _write_theme(folder, "#0a3d62")
    assert load_all_themes()["harbour"].accent == "#0a3d62"

    folder_mtime = themes_dir.stat().st_mtime_ns
    _write_theme(folder, "#c0392b")
    _bump(folder / "theme.json")
    os.utime(themes_dir, ns=(folder_mtime, folder_mtime))   # folder unchanged

    assert load_all_themes()["harbour"].accent == "#c0392b"


def test_a_stylesheet_added_to_a_theme_reaches_the_theme_list(themes_dir):
    folder = themes_dir / "harbour"
    _write_theme(folder, "#0a3d62")
    assert load_all_themes()["harbour"].custom_css_path == ""
    _write_theme(folder, "#0a3d62", css="h1 {}")
    assert load_all_themes()["harbour"].custom_css_path.endswith("theme.css")


def test_an_unchanged_theme_folder_is_not_scanned_again(themes_dir, monkeypatch):
    _write_theme(themes_dir / "harbour", "#0a3d62")
    load_all_themes()
    scans = []
    real = theme_loader.load_theme_from_dir
    monkeypatch.setattr(theme_loader, "load_theme_from_dir",
                        lambda d: scans.append(d) or real(d))
    load_all_themes()
    assert scans == []


def test_the_fingerprint_moves_with_every_file_a_theme_is_read_from(tmp_path):
    folder = tmp_path / "harbour"
    _write_theme(folder, "#0a3d62")
    theme = load_theme_from_dir(folder)
    seen = {theme_fingerprint(theme)}

    _write_theme(folder, "#0a3d62", css="h1 {}")
    seen.add(theme_fingerprint(theme))
    (folder / "fonts").mkdir()
    (folder / "fonts" / "Harbour-Regular.woff2").write_bytes(b"font")
    seen.add(theme_fingerprint(theme))
    (folder / "fonts" / "Harbour-Regular.woff2").write_bytes(b"font, longer")
    seen.add(theme_fingerprint(theme))

    assert len(seen) == 4
    assert theme_fingerprint(theme_loader.BUILTIN_THEMES["light"]) == ()


# ── The converter's stylesheet ───────────────────────────────────────────────

def test_the_render_context_follows_a_theme_edited_on_disk(themes_dir):
    pytest.importorskip("gi")
    from presence.converter import Converter
    folder = themes_dir / "harbour"
    _write_theme(folder, "#0a3d62")
    conv = Converter(theme="light")

    first = conv._render_context({"theme": "harbour"}, themes_dir)
    _write_theme(folder, "#c0392b")
    _bump(folder / "theme.json")
    second = conv._render_context({"theme": "harbour"}, themes_dir)

    assert "#0a3d62" in first.css
    assert "#c0392b" in second.css and "#0a3d62" not in second.css


def test_the_render_context_follows_the_decks_own_stylesheet(tmp_path):
    pytest.importorskip("gi")
    from presence.converter import Converter
    extra = tmp_path / "extra.css"
    extra.write_text(".slide { --mark: one; }")
    conv = Converter(theme="light")
    meta = {"custom_css": "extra.css"}

    first = conv._render_context(meta, tmp_path)
    extra.write_text(".slide { --mark: two; }")
    _bump(extra)
    second = conv._render_context(meta, tmp_path)

    assert "--mark: one" in first.css
    assert "--mark: two" in second.css


def test_an_unchanged_deck_reuses_its_stylesheet(tmp_path):
    pytest.importorskip("gi")
    from presence.converter import Converter
    conv = Converter(theme="light")
    assert conv._render_context({}, tmp_path) is conv._render_context({}, tmp_path)


# ── The chooser's preview pictures ───────────────────────────────────────────

def test_a_preview_picture_is_named_after_what_it_is_drawn_from(tmp_path):
    pytest.importorskip("gi")
    from presence.theme_manager_ui import ThumbCache
    from presence.slides.css import build_css
    folder = tmp_path / "harbour"
    _write_theme(folder, "#0a3d62")             # no theme.css: the old rule
    before = load_theme_from_dir(folder)        # kept its picture forever
    _write_theme(folder, "#c0392b")
    after = load_theme_from_dir(folder)

    def name(theme, ratio="16:9"):
        return ThumbCache.file_name(theme.slug,
                                    build_css(theme, 1280, 720, None), ratio)

    assert name(before) != name(after)
    assert name(after) != name(after, "4:3")
    assert name(after) == name(load_theme_from_dir(folder))
    assert name(after).startswith("harbour.")
