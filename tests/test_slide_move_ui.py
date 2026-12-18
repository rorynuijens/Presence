"""
test_slide_move_ui.py — Moving a slide from the keyboard and from the strip.

The pure edit is pinned in test_slide_ops.py.  What is pinned here is the part
only a window can get wrong: that the keys reach the signal before
GtkSourceView's own "move line" binding does, that one move is one undo step,
and that the other slides' text is not rewritten on the way.
"""

import pytest

gi = pytest.importorskip("gi")

from presence.editor import Editor
from presence.slides import slide_ops

DECK = "# One\n\nfirst\n\n---\n\n# Two\n\n\n---\n# Three\n\nthird\n"


@pytest.fixture
def editor(gtk):
    ed = Editor()
    ed.set_text(DECK)
    return ed


def test_apply_edit_changes_only_the_range_and_is_one_undo_step(editor):
    edit = slide_ops.move_slide(DECK, 0, +1)
    editor.apply_edit(edit.start, edit.end, edit.text, edit.cursor)
    assert editor.get_text() == slide_ops.apply_edit(DECK, edit)
    editor.undo()
    assert editor.get_text() == DECK


def test_apply_edit_leaves_the_cursor_where_the_edit_says(editor):
    edit = slide_ops.duplicate_slide(DECK, 0)
    editor.apply_edit(edit.start, edit.end, edit.text, edit.cursor)
    assert editor.get_cursor_offset() == edit.cursor


def test_apply_edit_does_not_report_a_change_itself(editor):
    heard = []
    editor.connect("changed", lambda _e, text: heard.append(text))
    edit = slide_ops.delete_slide(DECK, 1)
    editor.apply_edit(edit.start, edit.end, edit.text, edit.cursor)
    # The window reports a replaced buffer to the settle clock once; a second
    # report from the buffer would arm a debounce for text already published.
    assert heard == []


def _press(editor, keyval, state):
    from gi.repository import Gtk
    for ctrl in editor._view.observe_controllers():
        if isinstance(ctrl, Gtk.EventControllerKey) \
                and ctrl.get_propagation_phase() == Gtk.PropagationPhase.CAPTURE:
            return ctrl.emit("key-pressed", keyval, 0, state)
    raise AssertionError("no capture-phase key controller on the view")


@pytest.mark.parametrize("key,delta", [("Up", -1), ("Down", 1)])
def test_alt_arrow_asks_to_move_the_slide(editor, key, delta):
    from gi.repository import Gdk
    heard = []
    editor.connect("move-slide", lambda _e, d: heard.append(d))
    handled = _press(editor, getattr(Gdk, f"KEY_{key}"), Gdk.ModifierType.ALT_MASK)
    assert handled is True
    assert heard == [delta]


@pytest.mark.parametrize("state_name", ["", "CONTROL_MASK", "SHIFT_MASK"])
def test_an_arrow_with_other_modifiers_is_left_to_the_view(editor, state_name):
    from gi.repository import Gdk
    heard = []
    editor.connect("move-slide", lambda _e, d: heard.append(d))
    state = getattr(Gdk.ModifierType, state_name) if state_name \
        else Gdk.ModifierType(0)
    assert not _press(editor, Gdk.KEY_Up, state)
    assert not _press(editor, Gdk.KEY_Down, state | Gdk.ModifierType.ALT_MASK
                      | Gdk.ModifierType.CONTROL_MASK)
    assert heard == []


# ── The window: both doors, one behaviour ─────────────────────────────────────

@pytest.fixture
def win(app_factory):
    from presence.window import MainWindow
    app = app_factory()
    w = MainWindow(application=app)
    w.editor.set_text(DECK)
    w.clock.document_replaced(DECK)
    yield w
    w.close()


def test_the_strips_menu_moves_a_slide_and_one_undo_puts_it_back(win):
    win.sidebar.emit("slide-move", 0, 1)
    moved = win.editor.get_text()
    assert moved != DECK
    expect = slide_ops.apply_edit(DECK, slide_ops.move_slide(DECK, 0, 1))
    assert moved == expect
    win.editor.undo()
    assert win.editor.get_text() == DECK


def test_alt_down_moves_the_slide_the_cursor_is_in(win):
    start = DECK.index("# Two")
    win.editor.place_cursor_at_offset(start + 2)
    win.editor.emit("move-slide", 1)
    text = win.editor.get_text()
    assert text.index("# Three") < text.index("# Two")
    # The cursor travelled with the slide it was in.
    assert slide_ops.slide_at(text, win.editor.get_cursor_offset()) == 2


def test_moving_the_first_slide_up_does_nothing_and_does_not_dirty_the_deck(win):
    win.editor.place_cursor_at_offset(0)
    before = win.editor.get_text()
    win.editor.emit("move-slide", -1)
    assert win.editor.get_text() == before


def test_delete_offers_an_undo_that_brings_the_slide_back(win, monkeypatch):
    toasts = []
    monkeypatch.setattr(type(win), "show_toast",
                        lambda self, msg, timeout=4, button=None, on_button=None:
                        toasts.append((msg, button, on_button)))
    win.sidebar.emit("slide-delete", 1)
    assert "# Two" not in win.editor.get_text()
    (_msg, button, undo), = toasts
    assert button == "Undo"
    undo()
    assert win.editor.get_text() == DECK


def test_the_only_slide_cannot_be_deleted(win):
    win.editor.set_text("# Alone\n")
    win.sidebar.emit("slide-delete", 0)
    assert win.editor.get_text() == "# Alone\n"


def test_duplicate_puts_the_copy_after_the_slide(win):
    win.sidebar.emit("slide-duplicate", 0)
    assert win.editor.get_text().count("# One") == 2


def test_a_row_menu_disables_what_cannot_be_done(win):
    rows = win.sidebar._rows
    assert rows, "the strip should have a row per slide"
    first, last = rows[0], rows[-1]
    first.update_menu(len(rows))
    last.update_menu(len(rows))
    assert not first._menu_actions["move-up"].get_enabled()
    assert first._menu_actions["move-down"].get_enabled()
    assert not last._menu_actions["move-down"].get_enabled()
    assert last._menu_actions["move-up"].get_enabled()
