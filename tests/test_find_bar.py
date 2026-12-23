"""
test_find_bar.py — Finding moves on, and says where it is (1.12, I1).
"""

import time

import pytest


@pytest.fixture
def bar(gtk):
    import gi
    gi.require_version("GtkSource", "5")
    from gi.repository import GtkSource
    from presence.editor.find_bar import FindBar
    view = GtkSource.View()
    bar = FindBar()
    bar.attach(view)
    bar.buffer = view.get_buffer()
    bar.buffer.set_text("one cat, two cats, three Cats\n")
    bar.buffer.place_cursor(bar.buffer.get_start_iter())
    bar.view = view                 # keep it alive
    return bar


def settle(bar):
    """Let GtkSourceView finish counting, which it does when idle."""
    from gi.repository import GLib
    ctx, until = GLib.MainContext.default(), time.monotonic() + 3
    while bar._match_label.get_text() == "…" and time.monotonic() < until:
        ctx.iteration(False)
        time.sleep(0.002)
    return bar._match_label.get_text()


def selected(bar):
    bounds = bar.buffer.get_selection_bounds()
    return (bounds[0].get_offset(), bounds[1].get_offset()) if bounds else None


def look_for(bar, word):
    bar.open(replace=False)
    bar._search_entry.set_text(word)


def test_next_goes_round_all_matches(bar):
    look_for(bar, "cat")
    seen = []
    for _press in range(4):
        bar._find_next()
        seen.append((selected(bar)[0], settle(bar)))
    assert seen == [(4, "1 of 3"), (13, "2 of 3"), (25, "3 of 3"), (4, "1 of 3")]


def test_previous_goes_the_other_way(bar):
    look_for(bar, "cat")
    seen = []
    for _press in range(3):
        bar._find_prev()
        seen.append(selected(bar)[0])
    assert seen == [25, 13, 4]


def test_the_count_is_shown_before_moving_and_when_there_is_none(bar):
    look_for(bar, "cat")
    bar._search()
    assert settle(bar) == "3 results"
    bar._search_entry.set_text("dog")
    bar._search()
    assert settle(bar) == "No results"


def test_reopening_searches_for_the_word_that_is_still_there(bar):
    look_for(bar, "cat")
    bar._find_next()
    bar.clear()
    bar.buffer.place_cursor(bar.buffer.get_start_iter())
    bar.open(replace=False)
    assert settle(bar) == "3 results"
    bar._find_next()
    assert selected(bar) == (4, 7)


def test_reopening_on_a_selected_match_goes_to_the_next(bar):
    look_for(bar, "cat")
    bar._find_next()
    bar.clear()
    bar.open(replace=False)             # "cat" is still selected
    bar._find_next()
    assert selected(bar) == (13, 16)


def test_it_moves_on_when_the_entry_took_the_selection(bar):
    look_for(bar, "cat")
    seen = []
    for _press in range(3):
        bar._find_next()
        bar.buffer.place_cursor(bar.buffer.get_iter_at_mark(bar.buffer.get_insert()))
        seen.append((bar.buffer.props.cursor_position, settle(bar)))
    bar._find_prev()
    assert seen == [(4, "1 of 3"), (13, "2 of 3"), (25, "3 of 3")]
    assert selected(bar) == (13, 16)


def test_a_pattern_that_matches_no_text_stays_put(bar):
    bar._regex_btn.set_active(True)
    look_for(bar, "^")
    bar._find_next()                    # GtkSourceView leaves these out
    assert bar.buffer.props.cursor_position == 0


def test_replacing_does_not_find_its_own_text(bar):
    look_for(bar, "cat")
    bar._replace_entry.set_text("cat cat")
    for _press in range(4):             # the first press finds, the rest replace
        bar._replace_one()
    text = bar.buffer.get_text(*bar.buffer.get_bounds(), False)
    assert text == "one cat cat, two cat cats, three cat cats\n"


def test_replace_all_says_how_many(bar):
    look_for(bar, "cat")
    bar._replace_entry.set_text("dog")
    bar._replace_all()
    settle(bar)
    assert bar._match_label.get_text() == "Replaced 3"
    bar._find_next()
    assert settle(bar) == "No results"
