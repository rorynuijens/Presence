"""
A strip row takes only a drag that began in its own strip (#24b).

A row offers its index as a plain integer and the drop target accepts any
integer, so a row dragged out of another window's strip, or any integer from
anywhere, moved a slide here by the other deck's numbering.  The strip now
remembers which of its own rows is being dragged.
"""
import pytest

gi = pytest.importorskip("gi")

from presence.model import parse_deck

DECK = "# One\n\nfirst\n\n---\n\n# Two\n\nsecond\n\n---\n\n# Three\n\nthird\n"


class _Icon:
    """Gtk.DragIcon, for a drag the test has no real Gdk.Drag for."""

    @staticmethod
    def get_for_drag(_drag):
        return _Icon()

    @staticmethod
    def set_from_paintable(*_args):
        pass

    def set_child(self, _child):
        pass


@pytest.fixture(autouse=True)
def no_drag_icon(gtk, monkeypatch):
    import presence.sidebar as sidebar
    monkeypatch.setattr(sidebar.Gtk, "DragIcon", _Icon)


@pytest.fixture
def strip(gtk):
    from presence.sidebar import Sidebar
    sidebar = Sidebar()
    sidebar.update_from_deck(parse_deck(DECK))
    moves = []
    sidebar.connect("slides-reordered", lambda _s, a, b: moves.append((a, b)))
    return sidebar, moves


def test_a_drag_from_this_strip_moves_the_slide(strip):
    sidebar, moves = strip
    rows = sidebar._rows
    rows[0]._on_drag_begin(None, None)
    assert rows[2]._on_drop(None, 0, 0, 1) is True
    rows[0]._on_drag_end(None, None, False)
    # A row that was never laid out has no height, so any place is its lower half.
    assert moves == [(0, 2)]
    assert sidebar.dragging_from is None


def test_an_integer_from_anywhere_else_is_refused(strip):
    sidebar, moves = strip
    # Nothing is being dragged out of this strip: the 0 came from elsewhere.
    assert sidebar._rows[2]._on_drop(None, 0, 0, 1) is False
    assert moves == []


def test_another_strips_row_with_a_different_number_is_refused(strip):
    sidebar, moves = strip
    rows = sidebar._rows
    rows[1]._on_drag_begin(None, None)
    # A drag is under way here, but the integer dropped is not its row's.
    assert rows[2]._on_drop(None, 0, 0, 1) is False
    assert moves == []


def test_two_strips_do_not_take_each_others_rows(gtk):
    from presence.sidebar import Sidebar
    here, there = Sidebar(), Sidebar()
    for s in (here, there):
        s.update_from_deck(parse_deck(DECK))
    moves = []
    here.connect("slides-reordered", lambda _s, a, b: moves.append((a, b)))

    there._rows[0]._on_drag_begin(None, None)
    assert here._rows[2]._on_drop(None, 0, 0, 1) is False
    assert moves == []


# ── The slide lands where the line was (#79) ──────────────────────────────────

def _drop(strip, from_index, on, below):
    """Drop a row on the half of another, and say what order that gives."""
    sidebar, _moves = strip
    order = list(sidebar._rows)
    names = [row._title_label.get_label() for row in order]
    target = order[on]
    target.get_height = lambda: 100
    y = 90 if below else 10
    target._on_drop_motion(None, 0, y)
    line = [c for c in ("drop-above", "drop-below") if target.has_css_class(c)]
    order[from_index]._on_drag_begin(None, None)
    assert target._on_drop(None, from_index, 0, y) is True
    assert not target.has_css_class("drop-above")
    assert not target.has_css_class("drop-below")
    return line, names, [row._title_label.get_label() for row in sidebar._rows]


@pytest.mark.parametrize("below", [False, True])
@pytest.mark.parametrize("on", [0, 1, 2])
@pytest.mark.parametrize("from_index", [0, 1, 2])
def test_a_slide_lands_where_the_line_was(strip, from_index, on, below):
    line, before, after = _drop(strip, from_index, on, below)
    assert line == ["drop-below" if below else "drop-above"]
    moved = before[from_index]
    # The line, as a place between the rows, with the dragged one left out.
    gap = on + below
    expect = ([n for n in before[:gap] if n != moved] + [moved]
              + [n for n in before[gap:] if n != moved])
    assert after == expect
