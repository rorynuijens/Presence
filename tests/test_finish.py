"""
test_finish.py — 1.22: starting, keys, and what a talk leaves behind.

*  The inspector reads the themes when it is first seen (I31).
*  A key is written in accelerators.py and nowhere else (I32).
*  Ctrl+W is not W, and Shift alone is nothing (#62).
*  A talk's windows go when the talk ends (#63).
*  Packing a bundle never sees a file that is still being written (#64).

That a theme is drawn when its row is opened (I33) is in
test_theme_manager_ui.py, with the rest of that page.
"""
import gc
import re
import threading
import weakref
from pathlib import Path

import pytest

import presence
from presence.slides import bundle, files

gi = pytest.importorskip("gi")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GLib, Gtk                        # noqa: E402

from presence.accelerators import with_key                      # noqa: E402
from presence.bundle_packer import contents_of                  # noqa: E402
from tests.test_presenter import presenter, slideshow           # noqa: E402, F401

SOURCE = Path(presence.__file__).parent


# ── I31: a faster start ───────────────────────────────────────────────────────

@pytest.fixture
def window(app_factory):
    from presence.window import MainWindow
    win = MainWindow(application=app_factory())
    yield win
    win.destroy()


def test_a_window_reads_no_themes_until_the_inspector_is_seen(window):
    panel = window._inspector.theme_panel
    assert not panel._all_themes and not list(panel._chooser.cards())
    panel.emit("map")
    assert {c.slug for c in panel._chooser.cards()} >= {"light", "dark"}


def test_the_decks_theme_is_there_when_the_inspector_is_seen(window):
    from presence.model import parse_deck
    window.panels.sync_to_document(parse_deck("---\ntheme: dark\n---\n# One\n"))
    panel = window._inspector.theme_panel
    panel.emit("map")
    assert panel._preview_name.get_label() == "Dark"
    assert [c.slug for c in panel._chooser.cards() if c.get_active()] == ["dark"]


def test_a_theme_installed_later_is_shown_then(window, monkeypatch):
    from presence.slides import theme_loader
    from presence.slides.themes import Theme
    panel = window._inspector.theme_panel
    panel.select_theme("mine")
    panel.emit("map")
    assert panel._preview_name.get_label() == "Light"
    known = theme_loader.load_all_themes()
    monkeypatch.setattr(theme_loader, "load_all_themes",
                        lambda: known | {"mine": Theme(name="Mine", slug="mine")})
    panel.refresh_themes()
    assert panel._preview_name.get_label() == "Mine"


# ── I32: one table of keys ────────────────────────────────────────────────────

def test_a_tooltip_gets_its_key_from_the_table(window):
    assert window.present_button.get_tooltip_text() == "Present (F5)"
    assert window._open_btn.get_tooltip_text() == "Open… (Ctrl+O)"
    assert window._share_btn.get_tooltip_text() == "Export… (Ctrl+P for PDF)"
    assert window._build_chip.get_tooltip_text() == with_key(
        "Rebuild now", "win.convert")


def test_no_other_file_writes_a_key_of_the_table():
    for path in [*SOURCE.glob("*.py"), SOURCE / "ui" / "main-window.blp"]:
        for words in re.findall(r'_\("([^"]*)"\)', path.read_text()):
            assert not re.search(r"\((Ctrl\+|F\d)", words), (path.name, words)


# ── #62: the keys of a talk ───────────────────────────────────────────────────

CTRL, ALT, SUPER, SHIFT, LOCK = (
    Gdk.ModifierType.CONTROL_MASK, Gdk.ModifierType.ALT_MASK,
    Gdk.ModifierType.SUPER_MASK, Gdk.ModifierType.SHIFT_MASK,
    Gdk.ModifierType.LOCK_MASK)


@pytest.mark.parametrize("held", [CTRL, ALT, SUPER, CTRL | SHIFT])
def test_a_shortcut_does_nothing_to_the_talk(presenter, held):       # noqa: F811
    win = presenter()
    win._go_to(1)
    for key in (Gdk.KEY_w, Gdk.KEY_b, Gdk.KEY_g, Gdk.KEY_p, Gdk.KEY_Right):
        assert win.handle_key(key, held) is False
    assert (win._blank_color, win._current, win.overview_open) == ("", 1, False)
    assert not win._timer.paused


@pytest.mark.parametrize("key", [Gdk.KEY_Shift_L, Gdk.KEY_Control_L,
                                 Gdk.KEY_AudioRaiseVolume])
def test_only_a_key_of_the_talk_ends_a_blackout(presenter, key):     # noqa: F811
    win = presenter()
    win.handle_key(Gdk.KEY_B, LOCK)             # with Caps Lock on it is B too
    assert win._blank_color == "black"
    assert win.handle_key(key) is False
    assert win._blank_color == "black"
    assert win.handle_key(Gdk.KEY_Right) is True
    assert win._blank_color == ""


# ── #63: what a talk leaves behind ────────────────────────────────────────────

def _settle():
    context = GLib.MainContext.default()
    for _ in range(200):
        if not context.iteration(False):
            break
    gc.collect()


def test_the_presenter_goes_when_it_is_closed(gtk, monkeypatch):
    from presence.presenter.presenter_window import PresenterWindow
    from tests.test_presenter import FakeSlideshow
    monkeypatch.setattr(
        "presence.presenter.presenter_window.SlideshowWindow", FakeSlideshow)
    host = Gtk.Window()
    win = PresenterWindow("x", [{"title": "a", "notes": "", "body": "b"}] * 2,
                          [None, None], host)
    _settle()
    win.do_close_request()              # close() skips a window never shown
    win.destroy()
    gone = weakref.ref(win)
    del win
    _settle()
    assert gone() is None


def test_the_audience_screen_goes_too(gtk):
    from presence.presenter.slideshow_window import SlideshowWindow
    win = SlideshowWindow(pdf_path=None, n_steps=2, presenter_window=None,
                          parent_window=None)
    win.close_by_presenter()
    gone = weakref.ref(win)
    del win
    _settle()
    assert gone() is None


def test_the_end_of_a_talk_gives_its_memory_back(window, monkeypatch):
    from presence import talk_controller
    on = []
    monkeypatch.setattr(talk_controller, "release_unused",
                        lambda: on.append(threading.current_thread()))
    window.talks._on_closed(None)
    assert on == []                             # the windows are still there
    _settle()
    assert on == [threading.main_thread()]


# ── #64: packing while a save writes ──────────────────────────────────────────

def test_a_file_being_written_is_not_part_of_the_bundle(tmp_path):
    folder = tmp_path / "deck"
    folder.mkdir()
    (folder / "slides.md").write_text("# One\n")
    (folder / ".presence-notes.txt").write_text("the writer's own")
    before = contents_of(folder)
    seen = []

    def write(file):
        file.write(b"# One\n")
        seen.append(([p.name for p in bundle.files_in(folder)],
                     contents_of(folder), len(list(folder.iterdir()))))
    files.write_with(folder / "slides.md", write)
    assert seen == [([".presence-notes.txt", "slides.md"], before, 3)]
