"""
test_tint_repaint.py — A keystroke repaints the slide wash only where it typed.

The editor washes the slide the cursor is in, and in focus mode dims every
other one.  Both are tags across whole lines.  Repainting them means clearing
the tag from the whole buffer and laying it down again, which on a long deck
is the most expensive thing a keystroke can do.  It needs doing when the
cursor crosses into another slide, not when the writer types inside one.

So these tests check two things: typing inside a slide touches only the lines
the edit touched (fix #25a), and the tags left behind after any edit are
exactly what a full repaint would have painted.
"""

import random

import pytest

WASH = "presence-current-slide"
DIM = "presence-unfocused"


def _deck(n: int) -> str:
    return "\n---\n".join(f"# Slide {i}\n\nSome words on slide {i}.\n"
                          for i in range(n))


class TintSpy:
    """Records the lines each wash or dim tag call covered."""

    def __init__(self, buf) -> None:
        self.calls = []
        real_remove, real_apply = buf.remove_tag, buf.apply_tag

        def remove_tag(tag, start, end):
            if tag.get_property("name") in (WASH, DIM):
                self.calls.append(("remove", start.get_line(), end.get_line()))
            return real_remove(tag, start, end)

        def apply_tag(tag, start, end):
            if tag.get_property("name") in (WASH, DIM):
                self.calls.append(("apply", start.get_line(), end.get_line()))
            return real_apply(tag, start, end)

        buf.remove_tag, buf.apply_tag = remove_tag, apply_tag


def _editor(gtk, text: str, cursor_line: int, focus: bool = False):
    from presence.editor import Editor
    editor = Editor()
    editor.set_text(text)
    editor._update_badge_starts()
    editor.set_focus_mode(focus)
    buf = editor._buffer
    _ok, it = buf.get_iter_at_line(cursor_line)
    buf.place_cursor(it)
    return editor


def _tagged(editor, name: str) -> set:
    """Character offsets carrying the tag *name*."""
    buf = editor._buffer
    tag = buf.get_tag_table().lookup(name)
    it = buf.get_start_iter()
    found = set()
    while True:
        if it.has_tag(tag):
            found.add(it.get_offset())
        if not it.forward_char():
            break
    return found


def _repainted_from_scratch(editor) -> tuple[set, set]:
    """What the tags would be had the whole buffer just been painted."""
    from presence.editor import _NO_BLOCK
    editor._tinted_block = _NO_BLOCK
    editor._update_current_slide_tint()
    return _tagged(editor, WASH), _tagged(editor, DIM)


@pytest.mark.parametrize("focus", [False, True])
def test_typing_inside_a_slide_repaints_only_that_line(gtk, focus):
    editor = _editor(gtk, _deck(200), cursor_line=402, focus=focus)
    buf = editor._buffer
    spy = TintSpy(buf)

    it = buf.get_iter_at_mark(buf.get_insert())
    line = it.get_line()
    buf.insert(it, "x")

    assert spy.calls, "the typed line should have been repainted"
    assert all(line - 1 <= first and last <= line + 1
               for _op, first, last in spy.calls), spy.calls


def test_moving_to_another_slide_still_repaints_everything(gtk):
    editor = _editor(gtk, _deck(20), cursor_line=2)
    buf = editor._buffer
    spy = TintSpy(buf)

    _ok, it = buf.get_iter_at_line(30)
    buf.place_cursor(it)

    assert ("remove", 0, buf.get_line_count() - 1) in spy.calls


@pytest.mark.parametrize("focus", [False, True])
def test_after_any_edit_the_tags_match_a_full_repaint(gtk, focus):
    rng = random.Random(25)
    editor = _editor(gtk, _deck(8), cursor_line=6, focus=focus)
    buf = editor._buffer
    pieces = ["x", " ", "\n", "---", "\n---\n", "# T\n", "word"]

    for _ in range(150):
        n = buf.get_char_count()
        if n and rng.random() < 0.35:
            a = rng.randrange(n)
            b = min(n, a + rng.randrange(1, 6))
            buf.delete(buf.get_iter_at_offset(a), buf.get_iter_at_offset(b))
        else:
            buf.insert(buf.get_iter_at_offset(rng.randrange(n + 1)),
                       rng.choice(pieces))
        if rng.random() < 0.2:
            buf.place_cursor(buf.get_iter_at_offset(
                rng.randrange(buf.get_char_count() + 1)))

        now = _tagged(editor, WASH), _tagged(editor, DIM)
        assert now == _repainted_from_scratch(editor), buf.get_text(
            buf.get_start_iter(), buf.get_end_iter(), True)


def test_typing_at_the_start_of_a_slide_is_washed(gtk):
    # The character before a slide's first line is the divider's newline,
    # which is not washed, so the new letter must be painted on purpose.
    editor = _editor(gtk, "# A\n---\n# B\nbody\n---\n# C\n", cursor_line=2)
    buf = editor._buffer
    _ok, it = buf.get_iter_at_line(2)
    buf.insert(it, "Z")

    _ok, it = buf.get_iter_at_line(2)
    assert it.has_tag(buf.get_tag_table().lookup(WASH))
