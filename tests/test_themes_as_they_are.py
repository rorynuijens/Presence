"""
Themes, as 1.19 left them.

A theme is shown on a real slide wherever it is chosen or edited, a choice
made for one deck stays with that deck, and no theme is lost: not by closing
its editor, not by a malformed file, and not by a replacement that fails.
"""
import json
import shutil
from pathlib import Path

import pytest

from presence.slides import bundle, theme_loader
from presence.slides.files import swap_folder
from presence.slides.theme_install import install_theme
from presence.slides.theme_loader import load_all_themes, load_theme_from_dir
from presence.slides.theme_sample import (CALLOUTS, CONTENT, TITLE, draw_sample,
                                          sample_css)
from presence.slides.themes import BUILTIN_THEMES


def _theme(folder: Path, accent="#111111", **more) -> Path:
    folder.mkdir(parents=True)
    (folder / "theme.json").write_text(json.dumps(
        {"name": "Harbour", "slug": "harbour", "accent": accent, **more}))
    return folder


@pytest.fixture
def themes_dir(tmp_path, monkeypatch):
    d = tmp_path / "data" / "themes"
    d.mkdir(parents=True)
    monkeypatch.setattr(theme_loader, "user_themes_dir", lambda: d)
    return d


# ── I22, I23: a theme's picture is a slide ───────────────────────────────────

def test_the_sample_is_drawn_as_a_deck_is(monkeypatch):
    """The page a theme's rules are keyed on, which a hand-made one is not."""
    from presence.slides import live
    pages = []
    monkeypatch.setattr(live.LiveRenderer, "render",
                        lambda self, html, *rest: (pages.append(html), (b"", 0))[1])
    for index in (TITLE, CONTENT, CALLOUTS):
        draw_sample("", "16:9", index, 320, live.LiveRenderer())
    title, content, callouts = pages
    assert "title-slide" in title and "title-meta" in title
    assert 'data-layout="text"' in content and "progress-bar" in content
    for kind in ("tip", "info", "warning", "danger"):
        assert f"callout-{kind}" in callouts


def test_the_sample_has_the_shape_asked_for():
    from presence.slides.thumbnails_render import png_ratio
    css = sample_css(BUILTIN_THEMES["light"], "4:3")
    assert png_ratio(draw_sample(css, "4:3", CONTENT, 320)) == pytest.approx(4 / 3, abs=.01)


def test_a_stylesheet_being_written_stands_in_for_the_one_on_disk(tmp_path):
    folder = _theme(tmp_path / "harbour")
    (folder / "theme.css").write_text(".on-disk {}")
    theme = load_theme_from_dir(folder)
    assert ".on-disk" in sample_css(theme, "16:9")
    typed = sample_css(theme, "16:9", ".typed {}")
    assert ".typed" in typed and ".on-disk" not in typed
    assert ".on-disk" not in sample_css(theme, "16:9", "")


def test_the_preview_draws_one_at_a_time_and_then_the_latest(gtk, monkeypatch):
    from presence.theme_editor import preview
    started = []

    class Thread:
        def __init__(self, target, args, daemon):
            started.append(args)

        def start(self): pass

    monkeypatch.setattr(preview.threading, "Thread", Thread)
    css = [""]
    view = preview.ThemePreview()
    view._source = lambda: (BUILTIN_THEMES["light"], css[0])
    view._render()
    css[0] = "a"
    view._render()
    css[0] = "b"
    view._render()
    assert [args[1] for args in started] == [""]
    view._drawn(b"")
    assert [args[1] for args in started] == ["", "b"]
    view._drawn(b"")
    assert len(started) == 2
    view.shut_down()


def test_the_cards_ask_for_their_pictures_when_someone_looks(gtk, monkeypatch):
    from presence import theme_manager_ui as tmu
    from presence.theme_chooser import ThemeChooser
    asked = []
    monkeypatch.setattr(tmu, "_thumb_cache", type("C", (), {
        "get_async": lambda self, theme, ratio, done: asked.append((theme.slug, ratio))})())
    chooser = ThemeChooser(lambda slug: None, lambda *_a: None)
    themes = {slug: BUILTIN_THEMES[slug] for slug in ("dark", "light")}
    chooser.show_themes(themes, "light")
    chooser.set_ratio("4:3")
    assert asked == []
    monkeypatch.setattr(ThemeChooser, "get_mapped", lambda self: True)
    chooser.emit("map")
    assert asked == [("light", "4:3"), ("dark", "4:3")]     # the one in use first
    chooser._draw()                             # nothing is asked for twice
    assert len(asked) == 2
    chooser.set_ratio("16:9")
    assert asked[2:] == [("light", "16:9"), ("dark", "16:9")]


def test_a_card_keeps_a_small_picture(gtk):
    from presence.app_utils import small_texture
    png = draw_sample(sample_css(BUILTIN_THEMES["light"], "16:9"), "16:9", CONTENT, 640)
    texture = small_texture(png, 352)
    assert (texture.get_width(), texture.get_height()) == (352, 198)
    assert small_texture(b"not a picture", 352) is None


def test_the_shapes_of_a_theme_keep_a_picture_each(gtk, tmp_path, monkeypatch):
    """A 4:3 deck and a 16:9 one would otherwise take turns redrawing them all."""
    from presence import theme_manager_ui as tmu
    monkeypatch.setattr(tmu.GLib, "idle_add", lambda fn, *a: fn(*a))
    monkeypatch.setattr(tmu, "draw_sample", lambda *a: b"png")
    cache = tmu.ThumbCache()
    cache._dir = tmp_path
    theme = BUILTIN_THEMES["light"]
    for ratio in ("16:9", "4:3"):
        cache._load_or_render(theme, ratio, lambda png: None)
    assert len(list(tmp_path.glob("light.*.png"))) == 2
    # An edited theme replaces its own picture, in that shape only.
    import dataclasses
    cache._load_or_render(dataclasses.replace(theme, accent="#123456"), "4:3",
                          lambda png: None)
    assert len(list(tmp_path.glob("light.*.png"))) == 2


# ── I24: a choice stays with its deck ────────────────────────────────────────

@pytest.fixture
def window(app_factory, tmp_path, monkeypatch):
    from presence.window import MainWindow
    saved = []
    monkeypatch.setattr("presence.session.save_editor_prefs", saved.append)

    def make(text: str):
        from presence.prefs import EditorPrefs
        app = app_factory()
        app.editor_prefs = EditorPrefs()
        win = MainWindow(application=app)
        win.editor.set_text(text)
        win._inspector.theme_panel.refresh_themes()     # as when it is seen
        from presence.model import parse_deck
        win.panels.sync_to_document(parse_deck(text))
        saved.clear()
        return win, saved
    return make


def _choose(win, slug):
    panel = win._inspector.theme_panel
    next(c for c in panel._chooser.cards() if c.slug == slug).set_active(True)


def test_a_choice_for_a_deck_with_its_own_theme_stays_there(window):
    win, saved = window("---\ntheme: light\nratio: '16:9'\n---\n# One\n")
    _choose(win, "dark")
    panel = win._inspector.theme_panel
    panel._ratio_row.set_selected(panel._ratios.index("4:3"))
    assert "theme: dark" in win.editor.get_text()
    assert "ratio: '4:3'" in win.editor.get_text()
    assert (win.converter.theme, win.converter.ratio) == ("light", "16:9")
    assert saved == []


def test_a_choice_for_a_deck_that_names_none_is_the_apps(window):
    win, saved = window("# One\n")
    _choose(win, "dark")
    assert win.editor.get_text() == "# One\n"
    assert win.converter.theme == "dark"
    assert saved[-1]["theme"] == "dark"


def test_an_installed_theme_does_not_change_what_the_panel_shows(window):
    win, _saved = window("---\ntheme: dark\nratio: '4:3'\n---\n# One\n")
    panel = win._inspector.theme_panel
    panel.refresh_themes()                      # as the manage page asks
    assert panel._theme_row.get_subtitle() == BUILTIN_THEMES["dark"].name
    assert panel._shown_ratio() == "4:3"
    assert [c.slug for c in panel._chooser.cards() if c.get_active()] == ["dark"]


# ── #52: closing the editor asks ─────────────────────────────────────────────

@pytest.fixture
def editor(gtk, monkeypatch):
    from presence.theme_editor import ThemeEditor, dialog
    asked, closed = [], []
    monkeypatch.setattr(dialog, "ask_save_changes",
                        lambda parent, name, on_save, on_discard:
                        asked.append((name, on_save, on_discard)))
    monkeypatch.setattr(ThemeEditor, "force_close", lambda self: closed.append(self))
    made = []

    def make(theme=None):
        made.append(ThemeEditor(gtk.Window(), existing_theme=theme))
        return made[-1], asked, closed
    yield make
    for win in made:
        win._on_destroy()


def test_an_editor_with_nothing_changed_just_closes(editor):
    win, asked, closed = editor()
    assert not win.get_can_close()              # so Escape asks as well
    win.emit("close-attempt")
    assert closed == [win] and asked == []


def test_an_editor_with_changes_asks_first(editor):
    win, asked, closed = editor()
    win._name_row.set_text("Harbour")
    win.emit("close-attempt")
    [(name, on_save, on_discard)] = asked
    assert name == "Harbour" and closed == []
    assert on_save == win._on_install
    on_discard()
    assert closed == [win]


@pytest.mark.parametrize("change", [
    lambda win: win._on_colour_changed("accent", "#0a3d62"),
    lambda win: setattr(win, "_custom_css", ".x {}"),
    lambda win: win._bundled.add(Path("/fonts/Harbour-Bold.woff2")),
])
def test_every_part_of_a_theme_counts_as_work(editor, change):
    win, asked, closed = editor()
    change(win)
    win.emit("close-attempt")
    assert len(asked) == 1 and closed == []


# ── #53: a malformed theme is refused ────────────────────────────────────────

@pytest.mark.parametrize("text", [
    "[1]", '"x"', "null", '{"name": 5}', '{"slug": 7}', '{"name": "a", "bg": 3}',
    '{"body_font": ["x"]}', '{"base_size": [1]}', '{"base_size": "big"}',
    '{"base_size": Infinity}', "[" * 100_000,
])
def test_a_malformed_theme_is_refused_and_the_others_load(themes_dir, tmp_path, text):
    source = tmp_path / "bad"
    source.mkdir()
    (source / "theme.json").write_text(text)
    with pytest.raises(ValueError, match="theme.json"):
        install_theme(source)
    assert list(themes_dir.iterdir()) == []
    shutil.copytree(source, themes_dir / "bad")
    _theme(themes_dir / "harbour")
    assert "harbour" in load_all_themes()


def test_a_theme_json_that_is_not_text_is_refused(tmp_path):
    (tmp_path / "theme.json").write_bytes(b'{"name": "\xff\xfe"}')
    with pytest.raises(ValueError, match="not a text file"):
        load_theme_from_dir(tmp_path)


def test_what_a_theme_leaves_empty_is_the_default(tmp_path):
    light = BUILTIN_THEMES["light"]
    theme = load_theme_from_dir(_theme(
        tmp_path / "h", author=None, bg=None, base_size=None, version=2,
        callout_tip=[1, 2, 3]))
    assert (theme.author, theme.version) == ("Unknown", "2")
    assert (theme.bg, theme.base_size) == (light.bg, light.base_size)
    assert theme.callout_tip == light.callout_tip


# ── #54: the old one stays until the new one is there ────────────────────────

def _refuse_new(monkeypatch, name: str):
    """Moving a folder called *name* to where a theme belongs fails, once."""
    real, left = Path.replace, [1]

    def replace(self, target):
        if left and ".previous" not in self.name and Path(target).name == name:
            left.clear()
            raise OSError("no room")
        return real(self, target)
    monkeypatch.setattr(Path, "replace", replace)


def test_a_theme_survives_a_replacement_that_fails(themes_dir, tmp_path, monkeypatch):
    install_theme(_theme(tmp_path / "a" / "harbour"))
    newer = _theme(tmp_path / "b" / "harbour", "#222222")
    _refuse_new(monkeypatch, "harbour")
    with pytest.raises(OSError, match="no room"):
        install_theme(newer, replace=True)
    assert load_theme_from_dir(themes_dir / "harbour").accent == "#111111"
    assert install_theme(newer, replace=True).accent == "#222222"
    assert [p.name for p in themes_dir.parent.iterdir()] == ["themes"]


def test_a_bundle_keeps_its_theme_when_the_copy_fails(themes_dir, tmp_path, monkeypatch):
    _theme(themes_dir / "harbour", "#222222")
    deck = tmp_path / "work" / "deck"
    _theme(deck / "theme")
    text = "---\ntheme: harbour\n---\n# One\n"

    def full(*_args, **_kw):
        raise OSError("disk full")
    with monkeypatch.context() as m:
        m.setattr(bundle.shutil, "copytree", full)
        with pytest.raises(OSError, match="disk full"):
            bundle.carry_theme(deck, text)
    assert load_theme_from_dir(deck / "theme").accent == "#111111"

    bundle.carry_theme(deck, text)
    assert load_theme_from_dir(deck / "theme").accent == "#222222"
    # And nothing is left behind, in the bundle or beside it.
    assert [p.name for p in deck.iterdir()] == ["theme"]
    assert [p.name for p in deck.parent.iterdir()] == ["deck"]


def test_a_folder_goes_where_there_was_none(tmp_path):
    new = _theme(tmp_path / "new")
    swap_folder(new, tmp_path / "there", tmp_path / "spare")
    assert (tmp_path / "there" / "theme.json").is_file()
    assert not (tmp_path / "spare").exists() and not new.exists()
