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
``Editor.rescan()``).

Where the slides are is the document model's answer, the same one the strip
and the build use, so the bands and the divider tags are checked against it.
"""

import random

import pytest


# ── The bands are the deck's slides (#17) ────────────────────────────────────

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
 "fenced": "# A\n\n```\n---\n```\n\n---\n\n# B\n",
 "not_settings": "---\n# Slide one\n---\n\n# Two\n",
 "long_settings": "---\n" + "".join(f"k{i}: v\n" for i in range(60)) + "---\n\n# A\n\n---\n\n# B\n",
}


@pytest.mark.parametrize("name", list(DOCS))
def test_there_is_a_band_above_every_slide_the_deck_has(gtk, name):
    from presence.editor import Editor
    from presence.model import parse_deck
    from presence.slides.frontmatter import parse_frontmatter
    from presence.slides.splitter import split_slides

    text = DOCS[name]
    editor = Editor()
    editor.set_text(text)
    editor.blocks.rescan()

    slides = split_slides(parse_frontmatter(text)[1])
    deck = parse_deck(text)
    lines = text.split("\n")
    bands = editor.blocks.sep_bands
    # One band per slide, less the first when nothing fences it off.
    has_settings = deck.settings_lines is not None
    assert len(bands) == len(slides) - (0 if has_settings else 1) or (
        not slides and not bands)
    for num, line, title in bands:
        # Each band sits on a divider, above the slide it names.
        assert lines[line].strip() == "---", (name, line)
        assert deck.slides[num - 1].start_line > line
        assert title == deck.slides[num - 1].title


def test_a_fenced_rule_and_a_long_rule_draw_no_band(gtk):
    from presence.editor import Editor
    editor = Editor()
    editor.set_text(DOCS["fenced"])
    editor.blocks.rescan()
    assert [line for _n, line, _t in editor.blocks.sep_bands] == [6]

    editor.set_text(DOCS["long_sep"])
    editor.blocks.rescan()
    assert editor.blocks.sep_bands == []          # one slide, as the strip says


def test_a_settings_block_of_any_length_opens_the_first_slide(gtk):
    from presence.editor import Editor
    editor = Editor()
    editor.set_text(DOCS["long_settings"])
    editor.blocks.rescan()
    assert [line for _n, line, _t in editor.blocks.sep_bands] == [61, 65]
    assert editor.text.first_body_line() == 62


def test_a_block_that_is_not_settings_is_a_slide(gtk):
    from presence.editor import Editor
    editor = Editor()
    editor.set_text(DOCS["not_settings"])
    editor.blocks.rescan()
    assert editor.text.first_body_line() == 0
    assert [t for _n, _l, t in editor.blocks.sep_bands] == ["Two"]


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
    """The characters of every divider and step line, as the deck reads them."""
    from presence.model import parse_deck
    deck = parse_deck(text)
    sep, step, offset = set(), set(), 0
    for i, line in enumerate(text.split("\n")):
        if i in deck.separator_lines:
            sep.update(range(offset, offset + len(line)))
        elif i in deck.step_marker_lines:
            step.update(range(offset, offset + len(line)))
        offset += len(line) + 1
    return sep, step


def test_separators_stay_tagged_through_any_run_of_edits(gtk):
    from presence.editor import Editor
    rng = random.Random(161)
    # Fences among the tokens: opening one turns every divider below it
    # into code, and the tags have to follow without a full re-read.
    tokens = ["---", "+++", "\n", "\n", "text ", "-", "+", "  ", "# H\n",
              "```\n", "\n---\n", "^^^\n"]
    editor = Editor()
    editor.set_text("# One\n\n---\n\n# Two\n+++\nmore\n")
    editor.rescan()
    buf = editor._buffer

    for step in range(300):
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


def test_a_blank_line_above_a_divider_is_not_a_divider(gtk):
    from presence.editor import Editor
    editor = Editor()
    text = "# A\n\n---\n\n# B\n"
    editor.set_text(text)
    editor.rescan()
    # Only the "---" itself: the blank line above it used to be read as the
    # line after it, and tagged along.
    assert _tagged(editor, "presence-separator") == set(range(5, 8))


def test_opening_a_fence_untags_the_dividers_below_it(gtk):
    from presence.editor import Editor
    editor = Editor()
    editor.set_text("# A\n\n---\n\n# B\n\n---\n\n# C\n")
    editor.rescan()
    buf = editor._buffer
    buf.insert(buf.get_iter_at_offset(len("# A\n")), "```\n")
    assert _tagged(editor, "presence-separator") == set()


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


# ── A picture in code is not a picture ───────────────────────────────────────

def test_a_picture_tag_in_code_is_not_coloured_and_has_no_settings(gtk):
    from presence.editor import Editor
    editor = Editor()
    text = "```\n![a](a.png){left}\n```\n\n![b](b.png){left}\n"
    editor.set_text(text)
    editor.rescan()
    src = _spans(editor, "presence-img-src")
    assert [text[a:b] for a, b in src] == ["b.png"]

    editor.set_image_attrs((1, 0), "right")          # the example: left alone
    assert editor.get_text() == text
    editor.set_image_attrs((4, 0), "right")
    assert editor.get_text() == text.replace("(b.png){left}", "(b.png){right}")
