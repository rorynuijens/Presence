"""
test_editor_selection.py — Selection handling and the toolbar action set.

PyGObject's override of gtk_text_buffer_get_selection_bounds() returns
(start, end), not the C signature's (ok, start, end).  Unpacking three values
raised for every selection, so "select a word and make it bold" had been
broken since the initial release; it surfaced when the toolbar was cut down
and those actions moved to menus.  These tests pin the fixed behaviour.

The selection helpers take a buffer, so these need no display.
"""

import re
from pathlib import Path
from unittest.mock import MagicMock

import pytest

gi = pytest.importorskip("gi")
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

import presence  # noqa: E402
from presence.editor.actions import (  # noqa: E402
    EditorActions, selected_text, selection_bounds)


def buffer_of(text: str, select: bool = False) -> Gtk.TextBuffer:
    """A plain buffer of *text*, all of it selected when *select*."""
    buffer = Gtk.TextBuffer()
    buffer.set_text(text)
    if select:
        buffer.select_range(*buffer.get_bounds())
    return buffer


def test_selection_bounds_is_none_without_a_selection():
    assert selection_bounds(buffer_of("hello")) is None


def test_selection_bounds_returns_two_iters():
    stub = buffer_of("hello", select=True)
    bounds = selection_bounds(stub)
    assert bounds is not None
    start, end = bounds
    assert stub.get_text(start, end, True) == "hello"


def test_get_selection_reports_the_selected_text():
    stub = buffer_of("hello", select=True)
    assert selected_text(stub) == ("hello", True)


def test_get_selection_is_empty_without_a_selection():
    assert selected_text(buffer_of("hello")) == ("", False)


def test_get_selection_survives_a_selection_of_the_whole_buffer():
    """The regression: any selection at all used to raise ValueError."""
    stub = buffer_of("one two three", select=True)
    text, has_selection = selected_text(stub)
    assert has_selection is True
    assert text == "one two three"


# ── Toolbar action set ────────────────────────────────────────────────────────

EXPECTED_ACTIONS = {
    "heading-1", "heading-2", "heading-3", "bold", "italic", "strikethrough",
    "inline-code", "code-block", "blockquote", "bullet-list", "numbered-list",
    "link", "comment", "find", "find-replace",
}


def _commands() -> set[str]:
    """The formatting commands, and the two the editor adds to them."""
    return set(EditorActions(MagicMock()).commands) | {"find", "find-replace"}


def _menu_actions() -> list[str]:
    """What the overflow and context menus name, in ui/editor.blp."""
    source = Path(presence.__file__).with_name("ui") / "editor.blp"
    return re.findall(r'item \(_\("[A-Z].*?"\), "editor\.([a-z0-9-]+)"\)',
                      source.read_text())


def test_every_action_removed_from_the_toolbar_still_exists():
    """The bar was cut to slide structure; nothing may be dropped outright."""
    assert _commands() == EXPECTED_ACTIONS


def test_every_command_is_in_a_menu_and_every_item_has_a_command():
    assert set(_menu_actions()) == _commands()


def test_the_editor_publishes_every_command(gtk):
    from presence.editor import Editor
    editor = Editor()
    assert set(editor.actions.commands) == EXPECTED_ACTIONS
    for name in EXPECTED_ACTIONS:
        assert editor.activate_action(f"editor.{name}", None), name
