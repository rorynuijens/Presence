"""
test_syntax.py — Presence's marks, as the Markdown parser reads them.

What is code is not a mark; everything else reads as it did when each mark
was a pattern run over the text.  The old patterns are kept here to hold the
second half of that: an ordinary deck must split exactly where it always did.
"""

import random
import re
import time

import pytest

from presence.model import parse_deck
from presence.slides import syntax
from presence.slides.frontmatter import (extract_slide_directives,
                                         strip_slide_directives)
from presence.slides.image_attrs import extract_images_with_attrs
from presence.slides.splitter import (extract_speaker_notes, split_slides,
                                      split_two_columns)

MARKS = ["---", "|||", "^^^", "+++", "<!-- agenda -->"]


# ── A mark in code is code ───────────────────────────────────────────────────

CODE = {
    "fence":            "```\n{}\n```",
    "tilde fence":      "~~~ yaml\n```\n{}\n~~~",
    "fence left open":  "```\n{}",
    "indented code":    "text\n\n    first\n    {}\n    last",
    "fence in a list":  "1.  Run this:\n\n    ```\n    a\n    {}\n    b\n    ```",
}


@pytest.mark.parametrize("mark", MARKS)
@pytest.mark.parametrize("where", CODE)
def test_a_mark_in_code_is_code(where, mark):
    text = "# A\n\n" + CODE[where].format(mark)
    assert syntax.read(text).marks == ()
    deck = parse_deck(text)
    assert len(deck.slides) == 1
    slide = deck.slides[0]
    assert (slide.notes, slide.steps, slide.has_agenda) == ("", (), False)
    assert mark in slide.cleaned
    assert split_two_columns(text) is None


def test_a_deck_goes_on_after_a_code_block_that_holds_dividers():
    text = "# A\n\n```\n---\n---\n---\n```\n\n---\n\n# B\n\n---\n\n# C\n"
    deck = parse_deck(text)
    assert [s.title for s in deck.slides] == ["A", "B", "C"]
    assert sorted(deck.separator_lines) == [8, 12]


@pytest.mark.parametrize("text", [
    "```\n![a](a.png)\n```", "    ![a](a.png)", "write `![a](a.png)` here",
    "write \\![a](a.png) here"])
def test_a_picture_in_code_is_an_example_of_one(text):
    assert extract_images_with_attrs("# A\n\n" + text) == ("# A\n\n" + text, [])


@pytest.mark.parametrize("text", [
    "```\n<!-- reveal: lists -->\n```", "    <!-- class: quote -->"])
def test_a_setting_in_code_sets_nothing(text):
    text = "# A\n\n" + text
    assert extract_slide_directives(text) == {}
    assert strip_slide_directives(text) == text


# ── Where a mark may be ──────────────────────────────────────────────────────

@pytest.mark.parametrize("above", ["words", "- item", "> quote", "1. a\n   - b",
                                   "| a | b |\n|---|---|\n| 1 | 2 |", "# H"])
def test_a_mark_needs_no_blank_line_above_it(above):
    assert len(split_slides(f"{above}\n---\nnext")) == 2
    assert extract_speaker_notes(f"{above}\n^^^\nsay") == (above, "say")
    assert split_two_columns(f"{above}\n|||\nright") == [above, "right"]


@pytest.mark.parametrize("line", ["   ---", "---   ", " --- "])
def test_a_mark_may_have_a_little_space_around_it(line):
    assert split_slides(f"a\n{line}\nb") == ["a", "b"]


@pytest.mark.parametrize("line", ["----", "- - -", "***", "> ---", "- ---",
                                  "--- x"])
def test_what_only_looks_like_a_divider_divides_nothing(line):
    assert len(split_slides(f"a\n\n{line}\n\nb")) == 1


def test_two_dividers_in_a_row_are_one():
    # The second used to open a slide that began with a drawn line.
    assert split_slides("a\n---\n---\nb") == ["a", "b"]


def test_a_divider_on_the_last_line_is_a_divider():
    # Without a line break after it, it used to underline the words above
    # into a heading.
    assert split_slides("a\n---") == ["a"]


def test_a_slide_may_be_nothing_but_a_script():
    assert extract_speaker_notes("^^^\nsay this") == ("", "say this")


def test_windows_line_ends_divide_too():
    deck = parse_deck("# A\r\n\r\n```\r\n---\r\n```\r\n\r\n---\r\n\r\n# B\r\n")
    assert [s.title for s in deck.slides] == ["A", "B"]


# ── Pictures are found where they are ────────────────────────────────────────

@pytest.mark.parametrize("before", ["", "words ", "- ", "> ", "> - deep ",
                                    "1.  ", "  ", "## ", "| a | "])
@pytest.mark.parametrize("after", ["", " words", " ##", "  "])
def test_a_picture_is_found_at_its_place_in_the_text(before, after):
    tag = '![a red barn](b.png "Title"){left sepia}'
    text = f"# T\n\nfirst\nsecond\n\n{before}{tag}{after}\n\nend"
    (p,) = syntax.pictures(text)
    assert text[p.start:p.end] == tag
    assert text[slice(*p.alt_span)] == "a red barn"
    assert text[slice(*p.src_span)] == "b.png"
    assert text[slice(*p.attrs_span)] == "left sepia"
    assert text[p.start:p.tag_end] == '![a red barn](b.png "Title")'


def test_pictures_of_a_deck_are_placed_in_the_document():
    text = "---\ntitle: x\n---\n\n  ![a](a.png)\n\n---\n\n# B\n\n![b](b.png)\n\n^^^\n\n![c](c.png)\n"
    deck = parse_deck(text)
    found = [text[p.start:p.end] for s in deck.slides for p in s.pictures]
    assert found == ["![a](a.png)", "![b](b.png)", "![c](c.png)"]
    at = text.index("![b]")
    assert [p.start for p in deck.pictures_between(at, at + 11)] == [at]
    assert deck.pictures_between(at + 1, at + 11) == []


# ── The decks people already have ────────────────────────────────────────────

_OLD = {kind: re.compile(rf"\n[ \t]*{re.escape(mark)}[ \t]*\n") for mark, kind in
        [("---", syntax.SLIDE), ("|||", syntax.COLUMN), ("^^^", syntax.NOTES)]}

_ORDINARY = ["text", "# Head", "## Sub", "- item", "1. item", "> quote",
             "| a | b |\n|---|---|\n| 1 | 2 |", "Head\n====", "***", "----",
             "![a|left|30](b.png)", "words ![a](b.png){left} more",
             "<!-- class: quote -->", "`code`", "a line\nanother"]


def test_an_ordinary_deck_splits_where_it_always_did():
    rng = random.Random(6)
    for _ in range(1500):
        lines, marked = ["# S"], False
        for _ in range(rng.randint(0, 25)):
            marked = not marked and rng.random() < 0.3
            lines.append(rng.choice(["---", " --- ", "^^^", "|||"] if marked
                                    else _ORDINARY))
            lines += [""] * rng.choice([0, 0, 1, 2])
        text = "\n".join(lines) + "\n\nend\n"
        slides = [p.strip() for p in _OLD[syntax.SLIDE].split(text)]
        slides = [p for p in slides if p]
        assert split_slides(text) == slides, repr(text)
        for slide in slides:
            for kind in (syntax.COLUMN, syntax.NOTES):
                # A mark on a slide's own first or last line was missed.
                old = len(_OLD[kind].findall("\n" + slide + "\n"))
                assert len(syntax.read(slide).lines_of(kind)) == old, repr(slide)


# ── Fast enough to run on every keystroke ────────────────────────────────────

def _long_deck() -> str:
    return "\n\n---\n\n".join(f"## Slide {i}\n\n- one\n- two {i}\n\nWords."
                              for i in range(300))


def test_a_keystroke_reads_one_slide_again():
    text = _long_deck()
    parse_deck(text)
    before = syntax.read.cache_info().misses
    parse_deck(text.replace("two 150", "two 150x"))
    assert syntax.read.cache_info().misses - before == 1


def test_a_fence_left_open_does_not_read_the_deck_once_per_slide():
    text = "```\n" + _long_deck()
    before = syntax.read.cache_info().misses
    assert len(parse_deck(text).slides) == 1
    # Twice as far each time: 1, 2, 4 … 256, and the whole of it.
    assert syntax.read.cache_info().misses - before <= 12


def test_deep_nesting_is_read_without_failing():
    start = time.perf_counter()
    parse_deck(">" * 3000 + " a\n\n---\n\n" + "- " * 3000 + "b\n")
    assert time.perf_counter() - start < 5


# ── The page that describes all this ─────────────────────────────────────────

def test_the_syntax_page_names_everything_there_is():
    from pathlib import Path
    from presence.slides import image_attrs, renderer
    page = (Path(__file__).parents[1] / "docs" / "SYNTAX.md").read_text("utf-8")
    words = [m.replace("|", "\\|") for m in MARKS]
    words += image_attrs.IMAGE_PLACEMENTS + image_attrs.IMAGE_FITS
    words += [f"align-{a}" for a in image_attrs.IMAGE_ALIGNMENTS]
    words += image_attrs.IMAGE_FILTERS
    words += [f"[!{kind}]" for kind in renderer._CALLOUT_KINDS]
    assert [w for w in words if f"`{w}`" not in page] == []
