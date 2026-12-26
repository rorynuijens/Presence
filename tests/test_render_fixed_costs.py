"""
test_render_fixed_costs.py — A render does each fixed piece of work once (#25).

The slide under the cursor is laid out again every time the writer stops
typing.  Four things on that path used to be done again every time although
their answer could not have changed: making the themes folder, asking every
installed package for Pygments styles and lexers, building the code-block
pattern and formatter, and resolving each picture's path folder by folder.
These tests count each of them.
"""

import os
import threading
from pathlib import Path

import pytest

from presence.model import parse_deck
from presence.slides import renderer, theme_loader
from presence.slides.html import deck_to_html
from presence.slides.sources import LOCAL, OUTSIDE, SourcePolicy


# ── Pictures: one look at the disk each ──────────────────────────────────────

def _deck_with_pictures(folder: Path, n: int) -> str:
    pics = folder / "assets" / "photos"
    pics.mkdir(parents=True, exist_ok=True)
    from PIL import Image
    for i in range(n):
        Image.new("RGB", (40, 30)).save(pics / f"p{i}.png")
    slides = [f"# Slide {i}\n\nwords\n\n![pic {i}](assets/photos/p{i}.png)\n"
              for i in range(n)]
    return "\n---\n".join(slides)


def _count_disk_looks(monkeypatch) -> list:
    """What this thread looks at.  Another test's may still be at work."""
    seen = []
    here = threading.get_ident()
    for name in ("stat", "lstat"):
        real = getattr(os, name)

        def spy(path, *a, _real=real, **k):
            if threading.get_ident() == here:
                seen.append(os.fspath(path))
            return _real(path, *a, **k)
        monkeypatch.setattr(os, name, spy)
    return seen


@pytest.mark.parametrize("n", [10, 40])
def test_a_live_render_looks_at_each_picture_about_once(tmp_path, monkeypatch, n):
    deep = tmp_path / "a" / "b" / "c" / "d" / "deck"
    text = _deck_with_pictures(deep, n)
    deck = parse_deck(text)
    sources = SourcePolicy(deep)

    seen = _count_disk_looks(monkeypatch)
    deck_to_html(deck, "", None, base_url=str(deep), only_index=0,
                 sources=sources)

    on_pictures = [p for p in seen if p.endswith(".png")]
    elsewhere = [p for p in seen if not p.endswith(".png")]
    # Once each to screen it, and once more for the shape of the one on the
    # slide being laid out.
    assert len(on_pictures) <= n + 1, on_pictures
    # The folders above them are looked at once per render, not per picture.
    assert len(elsewhere) <= 12, elsewhere


def test_the_shortcut_resolves_exactly_as_path_resolve(tmp_path):
    deck = tmp_path / "deck"
    (deck / "assets").mkdir(parents=True)
    (deck / "assets" / "real.png").write_bytes(b"x")
    outside = tmp_path / "secret.png"
    outside.write_bytes(b"x")
    (deck / "assets" / "link.png").symlink_to(outside)
    (deck / "linked_dir").symlink_to(tmp_path)

    policy = SourcePolicy(deck)
    cases = {
        "assets/real.png": LOCAL,
        "assets/missing.png": LOCAL,
        "assets/link.png": OUTSIDE,          # a link out of the folder
        "linked_dir/secret.png": OUTSIDE,    # a folder that is a link out
        "assets/..": LOCAL,
        "assets/../..": OUTSIDE,
        "../secret.png": OUTSIDE,
        str(outside): OUTSIDE,
    }
    for src, verdict in cases.items():
        got, path = policy.check(src)
        assert got == verdict, src
        assert path == (deck / src).resolve(), src
    assert policy.is_file(policy.check("assets/real.png")[1])
    assert not policy.is_file(policy.check("assets/missing.png")[1])


# ── The themes folder is made once ───────────────────────────────────────────

def test_the_themes_folder_is_made_once(tmp_path, monkeypatch):
    monkeypatch.setattr(theme_loader, "_user_data_dir", lambda: tmp_path)
    made = []
    real_mkdir = Path.mkdir
    monkeypatch.setattr(Path, "mkdir",
                        lambda self, *a, **k: (made.append(self),
                                               real_mkdir(self, *a, **k)))
    folder = theme_loader.user_themes_dir()
    assert folder.is_dir() and folder in made
    made.clear()
    for _ in range(5):
        assert theme_loader.user_themes_dir() == folder
    assert made == []


def test_the_users_themes_are_listed_once_however_many_host_themes(
        tmp_path, monkeypatch):
    user = tmp_path / "user"
    host = tmp_path / "host"
    for i in range(6):
        (host / f"h{i}").mkdir(parents=True)
    user.mkdir()
    monkeypatch.setattr(theme_loader, "user_themes_dir", lambda: user)
    monkeypatch.setattr(theme_loader, "_flatpak_host_themes_dir", lambda: host)
    theme_loader.invalidate_theme_cache()

    listed = []
    real_iterdir = Path.iterdir
    monkeypatch.setattr(Path, "iterdir",
                        lambda self: (listed.append(self), real_iterdir(self))[1])
    try:
        theme_loader.load_all_themes()
    finally:
        theme_loader.invalidate_theme_cache()
    # Once to see whether the themes changed, once to load them.
    assert listed.count(user) <= 2, listed


# ── Pygments is asked once ───────────────────────────────────────────────────

pygments = pytest.importorskip("pygments")


def test_the_style_list_is_read_once(monkeypatch):
    import pygments.styles
    calls = []
    real = pygments.styles.get_all_styles
    monkeypatch.setattr(pygments.styles, "get_all_styles",
                        lambda: (calls.append(1), list(real()))[1])
    renderer._style_names.cache_clear()
    renderer.get_pygments_css.cache_clear()
    try:
        for style in ("friendly", "monokai", "friendly", "no-such-style"):
            assert ".highlight" in renderer.get_pygments_css(style)
    finally:
        renderer._style_names.cache_clear()
        renderer.get_pygments_css.cache_clear()
    assert len(calls) == 1


def test_each_language_is_looked_up_once(monkeypatch):
    calls = []
    real = renderer._find_lexer
    monkeypatch.setattr(renderer, "_find_lexer",
                        lambda name: (calls.append(name), real(name))[1])
    renderer._lexer_class.cache_clear()
    blocks = ("```python\nx = 1\n```\n\n```python\ny = 2\n```\n\n"
              "```nosuchlang\nplain\n```\n\n```nosuchlang\nmore\n```\n")
    try:
        renderer.render_slide_content(blocks)
        renderer.render_slide_content(blocks)
    finally:
        renderer._lexer_class.cache_clear()
    assert sorted(calls) == ["nosuchlang", "python"]


def test_a_language_pygments_does_not_know_is_still_shown(monkeypatch):
    html = renderer.render_slide_content("```nosuchlang\n  a < b\n```\n")
    assert 'class="language-nosuchlang"' in html
    assert "  a &lt; b" in html


def test_the_code_block_pattern_is_not_rebuilt(monkeypatch):
    import re
    compiled = []
    real = re.compile
    monkeypatch.setattr(re, "compile",
                        lambda *a, **k: (compiled.append(a[0]), real(*a, **k))[1])
    renderer.render_slide_content("```python\nx = 1\n```\n")
    assert not any("language-" in str(p) for p in compiled)
