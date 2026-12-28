"""
test_any_size.py — The main menu, the strip by keyboard, and narrow windows.

What a window looks like at a width needs a compositor and is looked at by
hand; pinned here is what decides it.
"""
import re
from pathlib import Path

import pytest

gi = pytest.importorskip("gi")

UI = Path(__file__).resolve().parent.parent / "src" / "presence" / "ui"
DECK = "# One\n\nfirst\n\n---\n\n# Two\n\nsecond\n\n---\n\n# Three\n\nthird\n"


@pytest.fixture
def win(app_factory):
    from presence.window import MainWindow
    w = MainWindow(application=app_factory())
    w.editor.set_text(DECK)
    w.clock.document_replaced(DECK)
    yield w
    w.close()


# ── The main menu (I46) ───────────────────────────────────────────────────────

def _actions(menu) -> list[str]:
    found = []
    for i in range(menu.get_n_items()):
        action = menu.get_item_attribute_value(i, "action", None)
        if action is not None:
            found.append(action.get_string())
        for link in ("section", "submenu"):
            inner = menu.get_item_link(i, link)
            if inner is not None:
                found += _actions(inner)
    return found


def test_the_menu_leaves_exporting_to_the_export_button(win):
    actions = _actions(win._menu_btn.get_menu_model())
    assert not [a for a in actions if a.startswith("win.export")]
    for kept in ("win.save", "win.open-pdf", "win.show-output",
                 "win.copy-pdf-path", "win.rehearse", "app.preferences",
                 "win.shortcuts", "win.guide"):
        assert kept in actions
    assert actions[-1] == "app.about"


def test_the_menu_is_the_last_button_of_the_header(win):
    # The first packed at the end is the one at the edge.
    text = (UI / "main-window.blp").read_text()
    first = text.index("[end]")
    assert text[first:].split("{")[0].split()[-1] == "menu_btn"


# ── The strip without a mouse (I47) ───────────────────────────────────────────

def _press(row, trigger: str) -> bool:
    """Do what the row's own shortcut for *trigger* does."""
    from gi.repository import Gtk
    for controller in row.observe_controllers():
        if type(controller) is not Gtk.ShortcutController:
            continue
        for i in range(controller.get_n_items()):
            shortcut = controller.get_item(i)
            if trigger in shortcut.get_trigger().to_string().split("|"):
                return shortcut.get_action().activate(
                    Gtk.ShortcutActionFlags.EXCLUSIVE, row, None)
    raise AssertionError(f"no shortcut for {trigger}")


def _titles(win) -> list[str]:
    return [row._title_label.get_label() for row in win.sidebar._rows]


def _focused(win) -> list[int]:
    return [i for i, row in enumerate(win.sidebar._rows) if row.is_focus()]


def test_alt_down_twice_moves_one_slide_two_places(win):
    rows = win.sidebar._rows
    rows[0].grab_focus()
    assert _press(rows[0], "<Alt>Down")
    assert _titles(win) == ["Two", "One", "Three"]
    assert _focused(win) == [1]
    assert _press(rows[1], "<Alt>Down")
    assert _titles(win) == ["Two", "Three", "One"]
    assert _focused(win) == [2]


def test_the_ends_of_the_deck_stop_a_move(win):
    rows = win.sidebar._rows
    assert not _press(rows[0], "<Alt>Up")
    assert not _press(rows[-1], "<Alt>Down")


def test_deleting_the_last_slide_leaves_the_focus_in_the_strip(win):
    rows = win.sidebar._rows
    rows[2].grab_focus()
    rows[2]._menu_actions["delete"].activate(None)
    assert _titles(win) == ["One", "Two"]
    assert _focused(win) == [1]


@pytest.mark.parametrize("trigger", ["Menu", "<Shift>F10"])
def test_a_key_opens_the_rows_menu(win, monkeypatch, trigger):
    from gi.repository import Gtk
    opened = []
    monkeypatch.setattr(Gtk.PopoverMenu, "popup", lambda self: opened.append(self))
    row = win.sidebar._rows[1]
    assert _press(row, trigger)
    assert opened == [row._context_menu]
    assert win.sidebar.selected_index() == 1


# ── One spinner (I48) ─────────────────────────────────────────────────────────

def test_nothing_uses_the_old_spinner():
    for path in [*UI.glob("*.blp"), *UI.parent.rglob("*.py")]:
        assert not re.search(r"Gtk\.Spinner\b", path.read_text()), path


# ── Room for the inspector (#77) ──────────────────────────────────────────────

def _strip_gives_way_at(win) -> int:
    return int(re.search(r"\d+", win._narrow_bp.get_condition().to_string())[0])


def test_the_strip_gives_way_sooner_with_the_inspector_open(win):
    from presence.sidebar import sidebar_width
    strip = sidebar_width(win.sidebar.thumbnail_width)
    assert _strip_gives_way_at(win) == strip + 540
    win._theme_panel_btn.set_active(True)
    # Beside both, the text still has more than the editor's own minimum.
    assert _strip_gives_way_at(win) >= strip + 300 + 360


def test_the_inspector_and_its_button_agree(win):
    split = win._right_split
    assert not split.get_show_sidebar()
    win._theme_panel_btn.set_active(True)
    assert split.get_show_sidebar()
    # Escape, or a click beside it, when it lies over the text.
    split.set_show_sidebar(False)
    assert not win._theme_panel_btn.get_active()


def test_a_change_of_width_never_opens_the_inspector(win):
    split = win._right_split
    split.set_collapsed(True)
    split.set_collapsed(False)
    assert not split.get_show_sidebar()
    split.set_show_sidebar(True)
    split.set_collapsed(True)
    assert split.get_show_sidebar()


# ── The presenter in half a screen (#78) ──────────────────────────────────────

def test_the_pace_never_decides_how_wide_the_presenter_is(gtk):
    from presence.presenter.timer import TalkTimer
    timer = TalkTimer()
    before = timer.measure(gtk.Orientation.HORIZONTAL, -1).minimum
    timer._pace_label.set_text("12:34 ahead · 12:34 ahead of rehearsal")
    assert timer.measure(gtk.Orientation.HORIZONTAL, -1).minimum <= before + 20


def test_a_narrow_presenter_puts_the_counts_below_each_other(gtk):
    from presence.presenter.timer import TalkTimer
    timer = TalkTimer()
    timer.set_property("compact", True)
    assert timer._counts.get_orientation() == gtk.Orientation.VERTICAL
    timer.set_property("compact", False)
    assert timer._counts.get_orientation() == gtk.Orientation.HORIZONTAL
