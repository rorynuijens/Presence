"""
test_slide_ops.py — Moving, duplicating and deleting a slide by editing text.

The rule these pin is the reason the module exists: an operation on one slide
changes that slide's text and the one it trades with, and **not one other
character of the document**.  Splitting the deck into slides and joining them
with a fixed separator would pass every test of "did the slides change order"
and still rewrite the writer's spacing — so most of what follows compares the
text outside the edit, byte for byte.
"""

import random

import pytest

from presence.slides.slide_ops import (
    DEFAULT_GAP, apply_edit, delete_slide, duplicate_slide, insert_slide,
    move_slide, move_slide_to, slide_at, slide_spans,
)
from presence.slides.splitter import split_slides
from presence.slides.frontmatter import parse_frontmatter


def slides_of(text: str) -> list:
    return split_slides(parse_frontmatter(text)[1])


# Decks in the shapes writers actually leave them: tidy, untidy, with
# frontmatter, notes, steps, columns, a fence that holds a "---".
DECKS = {
    "tidy": "# One\n\nfirst\n\n---\n\n# Two\n\nsecond\n\n---\n\n# Three\n\nthird\n",
    "tight": "# One\n---\n# Two\n---\n# Three",
    "untidy": "# One\n\n\n\n---\n# Two\n\n---\n\n\n\n# Three\n   \n---   \n# Four\n\n",
    "frontmatter": "---\ntheme: tokyo\n---\n\n# One\n\n---\n\n# Two\n\n---\n\n# Three\n",
    "notes": "# One\n\nbody\n^^^\nsay this\n\n---\n\n# Two\n^^^\nand this\n\n---\n\n# Three\n",
    "steps": "# One\n\n- a\n+++\n- b\n\n---\n\n# Two\n\n+++\ntext\n\n---\n\n# Three\n",
    "columns": "# One\n\nleft\n|||\nright\n\n---\n\n# Two\n\n---\n\n# Three\n",
    "fence": "# One\n\n```\n---\nnot a separator\n---\n```\n\n---\n\n# Two\n\n---\n\n# Three\n",
    "indented": "# One\n\n---\n\n    indented first line\n\n---\n\n# Three\n",
    "mixed_gaps": "# One\n\n---\n\n# Two\n---\n\n\n# Three\n\n\n---\n# Four\n",
    "no_trailing_newline": "# One\n\n---\n\n# Two\n\n---\n\n# Three",
    "empty_between": "# One\n\n---\n\n---\n\n# Two\n\n---\n\n# Three\n",
}
MANY = {k: v for k, v in DECKS.items() if len(slides_of(v)) >= 3}


# ── Where a slide is ──────────────────────────────────────────────────────────

@pytest.mark.parametrize("name", DECKS)
def test_each_span_is_exactly_the_slide_the_splitter_reports(name):
    text = DECKS[name]
    spans = slide_spans(text)
    # An indent on a slide's first line is part of its span; the splitter's
    # text leaves it off.
    assert [text[a:b].lstrip(" \t") for a, b in spans] == slides_of(text)


def test_the_slide_at_a_position_counts_the_gap_after_it_as_its_own():
    text = DECKS["tidy"]
    spans = slide_spans(text)
    assert slide_at(text, 0) == 0
    assert slide_at(text, spans[0][1]) == 0           # end of its text
    assert slide_at(text, spans[1][0] - 1) == 0       # on the line before slide 2
    assert slide_at(text, spans[1][0]) == 1
    assert slide_at(text, len(text)) == 2


def test_anything_before_the_first_slide_belongs_to_it():
    text = DECKS["frontmatter"]
    assert slide_at(text, 3) == 0


# ── Moving ────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("name", MANY)
@pytest.mark.parametrize("delta", [-1, 1])
def test_a_move_changes_nothing_outside_the_two_slides(name, delta):
    text = DECKS[name]
    n = len(slides_of(text))
    for index in range(n):
        if not 0 <= index + delta < n:
            assert move_slide(text, index, delta) is None
            continue
        edit = move_slide(text, index, delta)
        out = apply_edit(text, edit)
        assert out[:edit.start] == text[:edit.start]
        assert out.endswith(text[edit.end:])
        assert len(out) == len(text)
        # And exactly the two slides in the range changed places.
        expect = slides_of(text)
        expect[index], expect[index + delta] = expect[index + delta], expect[index]
        assert slides_of(out) == expect, (name, index, delta)


@pytest.mark.parametrize("name", MANY)
def test_the_separators_stay_where_they_were_written(name):
    text = DECKS[name]
    spans = slide_spans(text)
    n = len(spans)
    for index in range(n - 1):
        out = apply_edit(text, move_slide(text, index, +1))
        out_spans = slide_spans(out)
        # The text between every pair of slides is the text that was between
        # them before, not a fresh "\n\n---\n\n".
        gaps_before = [text[spans[i][1]:spans[i + 1][0]] for i in range(n - 1)]
        gaps_after = [out[out_spans[i][1]:out_spans[i + 1][0]] for i in range(n - 1)]
        assert gaps_after == gaps_before


@pytest.mark.parametrize("name", MANY)
def test_moving_down_and_back_up_restores_the_text_exactly(name):
    text = DECKS[name]
    n = len(slides_of(text))
    for index in range(n - 1):
        down = move_slide(text, index, +1)
        moved = apply_edit(text, down)
        up = move_slide(moved, down.slide, -1)
        assert apply_edit(moved, up) == text


def test_the_first_slide_cannot_go_up_nor_the_last_down():
    text = DECKS["tidy"]
    assert move_slide(text, 0, -1) is None
    assert move_slide(text, 2, +1) is None
    assert move_slide(text, 5, +1) is None
    assert move_slide(text, 1, 0) is None
    assert move_slide(text, 1, 2) is None


def test_a_deck_the_model_cannot_place_is_left_alone():
    # Not a slide anyone could mistake: no slides at all.
    assert move_slide("", 0, +1) is None
    assert move_slide("\n\n", 0, +1) is None


def test_a_fenced_separator_travels_with_its_slide():
    text = DECKS["fence"]
    out = apply_edit(text, move_slide(text, 0, +1))
    assert slides_of(out)[1] == slides_of(text)[0]
    assert "---\nnot a separator\n---" in slides_of(out)[1]


def test_frontmatter_is_not_touched_by_a_move():
    text = DECKS["frontmatter"]
    out = apply_edit(text, move_slide(text, 0, +1))
    assert out.startswith("---\ntheme: tokyo\n---\n")


# ── The cursor goes with the slide ────────────────────────────────────────────

def test_the_cursor_keeps_its_place_in_the_slide_that_moved():
    text = DECKS["tidy"]
    spans = slide_spans(text)
    cursor = spans[1][0] + 4                      # inside "# Two"
    edit = move_slide(text, 1, -1, cursor=cursor)
    out = apply_edit(text, edit)
    assert out[edit.cursor - 4:edit.cursor + 1] == text[cursor - 4:cursor + 1]
    assert slide_at(out, edit.cursor) == edit.slide == 0


def test_a_cursor_in_the_gap_after_a_slide_goes_to_the_end_of_its_text():
    text = DECKS["tidy"]
    spans = slide_spans(text)
    cursor = spans[0][1] + 1                      # on the blank line after it
    edit = move_slide(text, 0, +1, cursor=cursor)
    out = apply_edit(text, edit)
    assert slide_at(out, edit.cursor) == 1
    assert out[:edit.cursor].endswith("first")


def test_a_cursor_in_another_slide_leaves_the_cursor_at_the_start_of_the_moved_one():
    text = DECKS["tidy"]
    spans = slide_spans(text)
    edit = move_slide(text, 1, +1, cursor=spans[0][0])
    out = apply_edit(text, edit)
    assert out[edit.cursor:].startswith("# Two")


def test_the_cursor_at_the_very_end_of_the_last_slide_stays_with_it():
    text = DECKS["tidy"]
    edit = move_slide(text, 2, -1, cursor=len(text))
    out = apply_edit(text, edit)
    assert out[:edit.cursor].rstrip().endswith("third")


# ── Duplicating ───────────────────────────────────────────────────────────────

@pytest.mark.parametrize("name", DECKS)
def test_a_copy_goes_in_after_the_slide_and_nothing_else_moves(name):
    text = DECKS[name]
    n = len(slides_of(text))
    for index in range(n):
        edit = duplicate_slide(text, index)
        assert edit.start == edit.end                  # nothing replaced
        out = apply_edit(text, edit)
        assert out[:edit.start] == text[:edit.start]
        assert out.endswith(text[edit.end:])
        expect = slides_of(text)
        expect.insert(index + 1, expect[index])
        assert slides_of(out) == expect, (name, index)


def test_the_copy_is_set_off_the_way_the_deck_sets_slides_off():
    text = DECKS["tight"]                          # "\n---\n" between slides
    out = apply_edit(text, duplicate_slide(text, 0))
    assert out.startswith("# One\n---\n# One\n---\n# Two")


def test_the_last_slide_has_no_separator_to_copy_so_it_gets_the_standard_one():
    text = DECKS["tight"]
    out = apply_edit(text, duplicate_slide(text, 2))
    assert out.endswith("# Three" + DEFAULT_GAP + "# Three")


def test_the_cursor_goes_to_the_copy():
    text = DECKS["tidy"]
    spans = slide_spans(text)
    edit = duplicate_slide(text, 0, cursor=spans[0][0] + 2)
    out = apply_edit(text, edit)
    assert edit.slide == 1
    assert slide_at(out, edit.cursor) == 1
    assert out[edit.cursor - 2:edit.cursor] == "# "


# ── Deleting ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("name", MANY)
def test_a_delete_takes_the_slide_and_one_separator_and_nothing_else(name):
    text = DECKS[name]
    n = len(slides_of(text))
    for index in range(n):
        edit = delete_slide(text, index)
        out = apply_edit(text, edit)
        assert out[:edit.start] == text[:edit.start]
        assert out.endswith(text[edit.end:])
        expect = slides_of(text)
        del expect[index]
        assert slides_of(out) == expect, (name, index)


def test_deleting_the_only_slide_is_refused():
    assert delete_slide("# Alone\n", 0) is None


def test_the_cursor_lands_on_the_slide_that_took_the_place():
    text = DECKS["tidy"]
    edit = delete_slide(text, 1)
    out = apply_edit(text, edit)
    assert out[edit.cursor:].startswith("# Three")
    last = delete_slide(text, 2)
    out = apply_edit(text, last)
    assert last.slide == 1
    assert out[:last.cursor].rstrip().endswith("second")


# ── Any deck, any operation ───────────────────────────────────────────────────

def test_random_operations_never_touch_text_outside_their_range():
    rng = random.Random(1618)
    text = DECKS["untidy"]
    for _ in range(200):
        n = len(slides_of(text))
        index = rng.randrange(n)
        op = rng.choice(["up", "down", "dup", "del"])
        edit = {"up": lambda: move_slide(text, index, -1),
                "down": lambda: move_slide(text, index, +1),
                "dup": lambda: duplicate_slide(text, index),
                "del": lambda: delete_slide(text, index)}[op]()
        if edit is None:
            continue
        out = apply_edit(text, edit)
        assert out[:edit.start] == text[:edit.start], op
        assert out.endswith(text[edit.end:]), op
        text = out
    assert slides_of(text), "the deck should never end up empty"


# ── Dragging a slide to another place (#18) ──────────────────────────────────

@pytest.mark.parametrize("name", MANY)
@pytest.mark.parametrize("move", [(0, 2), (2, 0), (0, 1), (1, 0)])
def test_a_drag_reorders_the_slides_and_keeps_every_gap(name, move):
    text = DECKS[name]
    index, target = move
    edit = move_slide_to(text, index, target)
    out = apply_edit(text, edit)

    expected = slides_of(text)
    expected.insert(target, expected.pop(index))
    assert slides_of(out) == expected
    # The separators and blank lines are the ones the writer typed, in the
    # same places, and nothing outside the slides that moved is touched.
    spans, after = slide_spans(text), slide_spans(out)
    gaps = [text[spans[i][1]:spans[i + 1][0]] for i in range(len(spans) - 1)]
    assert gaps == [out[after[i][1]:after[i + 1][0]] for i in range(len(after) - 1)]
    assert out[:edit.start] == text[:edit.start]
    assert out[edit.start + len(edit.text):] == text[edit.end:]
    assert out[edit.cursor:].lstrip(" \t").startswith(slides_of(text)[index])
    assert edit.slide == target


def test_a_drag_keeps_an_indented_first_line():
    # Re-joining split slides stripped this indent, which turned the code
    # block into a paragraph.
    text = DECKS["indented"]
    out = apply_edit(text, move_slide_to(text, 1, 0))
    assert out.startswith("    indented first line")


def test_a_drag_to_the_same_place_or_off_the_deck_does_nothing():
    text = DECKS["tidy"]
    assert move_slide_to(text, 1, 1) is None
    assert move_slide_to(text, 0, 3) is None
    assert move_slide_to(text, -1, 0) is None


def test_a_drag_is_the_same_as_that_many_single_moves():
    rng = random.Random(18)
    for name in MANY:
        text = DECKS[name]
        n = len(slides_of(text))
        for _ in range(20):
            a, b = rng.randrange(n), rng.randrange(n)
            if a == b:
                continue
            stepped, i = text, a
            while i != b:
                d = 1 if b > i else -1
                stepped = apply_edit(stepped, move_slide(stepped, i, d))
                i += d
            assert apply_edit(text, move_slide_to(text, a, b)) == stepped


# ── Adding a slide (#18) ─────────────────────────────────────────────────────

@pytest.mark.parametrize("name", DECKS)
def test_a_new_slide_goes_in_after_the_one_asked_for_and_nothing_else_moves(name):
    text = DECKS[name]
    for after in range(-1, len(slides_of(text))):
        edit = insert_slide(text, after, "## New")
        out = apply_edit(text, edit)
        expected = slides_of(text)
        expected.insert(after + 1, "## New")
        assert slides_of(out) == expected, (name, after)
        assert out[:edit.start] == text[:edit.start]
        assert out[edit.start + len(edit.text):] == text[edit.end:]
        assert out[edit.cursor:].startswith("## New")
        assert edit.slide == after + 1


@pytest.mark.parametrize("text", ["", "---\ntheme: x\n---\n", "---\ntheme: x\n---"])
def test_a_deck_with_no_slides_gets_the_new_one_as_its_first(text):
    edit = insert_slide(text, 0, "## New")
    out = apply_edit(text, edit)
    assert slides_of(out) == ["## New"]
    assert out.startswith(text)


def test_moving_an_indented_slide_up_takes_its_indent_with_it():
    # The indent belonged to the gap, so Alt+Up left it behind on the slide
    # that moved down, and "# One" became a code block.
    text = DECKS["indented"]
    out = apply_edit(text, move_slide(text, 1, -1))
    assert out == "    indented first line\n\n---\n\n# One\n\n---\n\n# Three\n"
