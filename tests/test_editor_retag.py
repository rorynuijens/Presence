"""
test_editor_retag.py — What one keystroke costs the editor.

Every keystroke used to cost four reads of the whole document: the change
signal read the text back, the band scan asked the buffer for each line four
times over, the separator pass read every line again, and the image-tag pass
cleared every tag in the buffer and re-ran its pattern over all of it.  A
long deck made typing wait on all four.

Now an edit says which lines it touched, those lines are re-tagged and nothing
else is, the text is read once however many parts ask for it, and the whole
document is re-tagged only when the writer has stopped (SettleClock calls
``Editor.rescan()``).  The band scan reads the same text in one piece — and has
to give exactly the answers it gave reading line by line, which is what the
reference documents below pin: their expected values were recorded from the
line-by-line scan before it was replaced.
"""

import random

import pytest


# ── What the band scan has always answered ────────────────────────────────────

DOCS = {
 "plain": "# One\n\ntext\n\n---\n\n# Two\n\nmore\n",
 "frontmatter": "---\ntheme: tokyo\n---\n\n# First\n\nbody\n\n---\n\n## Second\n",
 "notes": "# A\n\nbody\n^^^\nnotes here\n\n---\n\n# B\n\n^^^\nonly notes\n",
 "steps": "# A\n\n- one\n+++\n- two\n+++\n\n---\n\n# B\n+++\ntext\n",
 "leading_blank": "\n\n\n# Late title\n\n---\n\n\n\nbody only\n",
 "long_sep": "# A\n\n-----\n\n# B\n\n----   \n\n# C",
 "empty_slides": "---\n---\n\n---\n# x\n",
 "no_trailing_newline": "# A\n---\n# B",
 "just_text": "hello",
 "empty": "",
 "heading_inline": "# **Bold** and `code` [link](x)\n\n---\n\n#   Spaced   \n",
 "fm_unclosed": "---\ntheme: x\n\n# A\n\n---\n\n# B\n",
 "tabs_ws": "# A\t\n  \n\t\n---  \n# B\n",
}

EXPECTED_BANDS = {'plain': [[(1, 0), (2, 5)], [(0, 3), (5, 9)], [(2, 4, 'Two')], []],
 'frontmatter': [[(1, 3), (2, 9)],
                 [(3, 7), (9, 11)],
                 [(1, 2, 'First'), (2, 8, 'Second')],
                 []],
 'notes': [[(1, 0), (2, 7)], [(0, 3), (7, 9)], [(2, 6, 'B')], []],
 'steps': [[(1, 0), (2, 8)], [(0, 6), (8, 12)], [(2, 7, 'B')], [3, 5, 10]],
 'leading_blank': [[(1, 2), (2, 8)], [(0, 4), (6, 10)], [(2, 5, 'Slide 2')], []],
 'long_sep': [[(1, 0), (2, 3), (3, 7)],
              [(0, 1), (3, 5), (7, 8)],
              [(2, 2, 'B'), (3, 6, 'C')],
              []],
 'empty_slides': [[(1, 4)], [(4, 5)], [(1, 3, 'x')], []],
 'no_trailing_newline': [[(1, 0), (2, 2)], [(0, 1), (2, 2)], [(2, 1, 'B')], []],
 'just_text': [[(1, 0)], [(0, 0)], [], []],
 'empty': [[(1, 0)], [(0, 0)], [], []],
 'heading_inline': [[(1, 0), (2, 3)], [(0, 1), (3, 5)], [(2, 2, 'Spaced')], []],
 'fm_unclosed': [[(1, 6)], [(6, 8)], [(1, 5, 'B')], []],
 'tabs_ws': [[(1, 0), (2, 4)], [(0, 3), (4, 5)], [(2, 3, 'B')], []]}


@pytest.mark.parametrize("name", list(DOCS))
def test_the_band_scan_answers_as_the_line_by_line_scan_did(gtk, name):
    from presence.editor import Editor
    editor = Editor()
    editor.set_text(DOCS[name])
    editor._update_badge_starts()

    got = [editor._badge_starts, editor._slide_ranges,
           editor._sep_bands, editor._step_bands]
    assert got == EXPECTED_BANDS[name]


def test_the_one_piece_read_matches_the_line_reader_on_any_text(gtk):
    # Includes the quirk that matters: an empty line reads as the line after
    # it, because forward_to_line_end() moves on from a line's own end.
    from presence.editor import Editor
    rng = random.Random(16)
    pieces = ["", "", "text", "  ", "\t", "---", "----  ", "^^^", "+++",
              "# Head", "![a](b.png)", "   padded   "]
    editor = Editor()
    for _ in range(60):
        text = "\n".join(rng.choice(pieces) for _ in range(rng.randint(1, 25)))
        editor.set_text(text)
        n = editor._buffer.get_line_count()
        assert editor._line_texts() == [editor._get_line_text(i)
                                        for i in range(n)], repr(text)


# ── A keystroke touches only its own lines ────────────────────────────────────

def _deck(n: int) -> str:
    return "\n---\n".join(f"# Slide {i}\n\n![pic {i}](a{i}.png)" for i in range(n))


class Spy:
    """Records which lines each markup-tag call and each text read covers."""

    MARKUP = {"presence-separator", "presence-step", "presence-img-punct",
              "presence-img-desc", "presence-img-src", "presence-img-attrs"}

    def __init__(self, buf) -> None:
        self.tag_calls = []        # (op, first_line, last_line)
        self.reads = []            # (start_offset, end_offset)
        real_remove, real_apply, real_text = (
            buf.remove_tag, buf.apply_tag, buf.get_text)
        self.real_text = real_text

        def remove_tag(tag, start, end):
            if tag.get_property("name") in self.MARKUP:
                self.tag_calls.append(
                    ("remove", start.get_line(), end.get_line()))
            return real_remove(tag, start, end)

        def apply_tag(tag, start, end):
            if tag.get_property("name") in self.MARKUP:
                self.tag_calls.append(
                    ("apply", start.get_line(), end.get_line()))
            return real_apply(tag, start, end)

        def get_text(start, end, hidden):
            self.reads.append((start.get_offset(), end.get_offset()))
            return real_text(start, end, hidden)

        buf.remove_tag, buf.apply_tag, buf.get_text = (
            remove_tag, apply_tag, get_text)


def test_a_keystroke_retags_only_the_line_it_touched(gtk):
    from presence.editor import Editor
    editor = Editor()
    editor.set_text(_deck(200))
    editor.rescan()
    buf = editor._buffer
    spy = Spy(buf)

    _ok, it = buf.get_iter_at_line(300)
    line = it.get_line()
    buf.insert(it, "x")

    assert spy.tag_calls, "the edit should have been re-tagged"
    # Its own line, the one above (a separator reaches up to the blank line
    # over it), and the line break that ends it — and nothing further.
    assert all(first >= line - 1 and last <= line + 1
               for _op, first, last in spy.tag_calls), spy.tag_calls


def test_a_keystroke_reads_the_whole_document_once(gtk):
    from presence.editor import Editor
    editor = Editor()
    editor.set_text(_deck(200))
    editor.rescan()
    buf = editor._buffer
    spy = Spy(buf)

    _ok, it = buf.get_iter_at_line(300)
    buf.insert(it, "x")

    whole = [r for r in spy.reads if r == (0, buf.get_char_count())]
    assert len(whole) == 1, f"{len(whole)} whole-document reads"
    # And nothing reads the document a line at a time any more.
    assert len(spy.reads) < 10, len(spy.reads)


def test_the_cached_text_is_never_stale(gtk):
    from presence.editor import Editor
    editor = Editor()
    editor.set_text("one")
    assert editor.get_text() == "one"

    # A reader that gets in between the notice of an edit and the edit.
    seen = []
    editor._buffer.connect("insert-text",
                           lambda *_: seen.append(editor.get_text()))
    editor._buffer.insert(editor._buffer.get_end_iter(), " two")

    assert seen == ["one"]
    assert editor.get_text() == "one two"
    editor._buffer.delete(editor._buffer.get_start_iter(),
                          editor._buffer.get_iter_at_offset(4))
    assert editor.get_text() == "two"


# ── The tags stay right as the text changes ───────────────────────────────────

def _tagged(editor, tag_name) -> set:
    """The character offsets carrying *tag_name*."""
    buf = editor._buffer
    tag = buf.get_tag_table().lookup(tag_name)
    return {off for off in range(buf.get_char_count() + 1)
            if buf.get_iter_at_offset(off).has_tag(tag)}


def _spans(editor, tag_name):
    """The (start, end) runs carrying *tag_name*, from the character set."""
    runs = []
    for off in sorted(_tagged(editor, tag_name)):
        if runs and runs[-1][1] == off:
            runs[-1][1] = off + 1
        else:
            runs.append([off, off + 1])
    return [tuple(r) for r in runs]


def _expected_marker_chars(text):
    """
    What the line-by-line pass tagged, written out again in plain Python:
    each line is read through GTK's end-of-line move, which from an empty
    line goes on to the end of the next one — so a blank line above ``---``
    is tagged with it, newline and all.
    """
    lines, n = text.split("\n"), len(text.split("\n"))
    sep, step, offset = set(), set(), 0
    for i, line in enumerate(lines):
        read, end = line, offset + len(line)
        if line == "" and i + 1 < n:
            read, end = lines[i + 1], offset + 1 + len(lines[i + 1])
        if read.strip() == "---":
            sep.update(range(offset, end))
        elif read.strip() == "+++":
            step.update(range(offset, end))
        offset += len(line) + 1
    return sep, step


def test_separators_stay_tagged_through_any_run_of_edits(gtk):
    from presence.editor import Editor
    rng = random.Random(161)
    tokens = ["---", "+++", "\n", "\n", "text ", "-", "+", "  ", "# H\n"]
    editor = Editor()
    editor.set_text("# One\n\n---\n\n# Two\n+++\nmore\n")
    buf = editor._buffer

    for step in range(150):
        n = buf.get_char_count()
        if n and rng.random() < 0.4:
            a = rng.randrange(n)
            buf.delete(buf.get_iter_at_offset(a),
                       buf.get_iter_at_offset(min(n, a + rng.randint(1, 6))))
        else:
            buf.insert(buf.get_iter_at_offset(rng.randint(0, n)),
                       rng.choice(tokens))
        text = editor.get_text()
        sep, steps = _expected_marker_chars(text)
        assert _tagged(editor, "presence-separator") == sep, (step, text)
        assert _tagged(editor, "presence-step") == steps, (step, text)


def test_an_edited_picture_tag_is_coloured_as_you_type(gtk):
    from presence.editor import Editor
    editor = Editor()
    editor.set_text("intro\n\n![](pic.png)\n")
    buf = editor._buffer
    # Type a description into the empty brackets.
    for i, ch in enumerate("a barn"):
        buf.insert(buf.get_iter_at_offset(len("intro\n\n![") + i), ch)

    text = editor.get_text()
    assert text == "intro\n\n![a barn](pic.png)\n"
    desc = _spans(editor, "presence-img-desc")
    src = _spans(editor, "presence-img-src")
    assert [text[a:b] for a, b in desc] == ["a barn"]
    assert [text[a:b] for a, b in src] == ["pic.png"]


def test_the_settle_point_catches_a_description_that_runs_over_lines(gtk):
    from presence.editor import Editor
    editor = Editor()
    # A picture tag one bracket short of whole, over two lines.
    editor.set_text("![a\nb](x.png")
    buf = editor._buffer
    # Closing it touches only the second line, and the first line — where the
    # tag begins — is outside what an edit can see.
    buf.insert(buf.get_end_iter(), ")")
    text = editor.get_text()
    assert [text[a:b] for a, b in _spans(editor, "presence-img-src")] == []

    editor.rescan()                     # the settle point

    assert [text[a:b] for a, b in _spans(editor, "presence-img-src")] == ["x.png"]


# ── The settle clock is what asks for the whole-document pass ────────────────

def test_a_published_document_is_re_tagged_whole_once():
    from tests.test_settle_clock import FakeWindow, QuickClock, _spin
    win = FakeWindow()
    c = QuickClock(win)
    try:
        c.on_editor_changed(None, "# A")
        assert win.editor.rescans == 0          # a keystroke alone: not yet
        _spin(150)
        assert win.editor.rescans == 1          # the pause: once
        c.on_editor_changed(None, "# A")        # the same words again
        _spin(150)
        assert win.editor.rescans == 1          # nothing new to re-tag
    finally:
        c.stop()
