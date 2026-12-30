"""
test_model.py — One reading of a document, and every part agreeing with it.

The deck is read once, by ``presence.model.parse_deck``, and the build, the
strip, the editor's bands, the word count and the slide moves all ask that
reading.  These pin that the reading says what the splitter always said
about which slides there are, and where each one really is, which the old
search-for-it approach got wrong whenever the same words appeared twice.
"""

import random
import re
from pathlib import Path

import pytest

from presence.model import parse_deck
from presence.slides.frontmatter import parse_frontmatter
from presence.slides.splitter import (right_column_start, split_slides,
                                      split_two_columns)
from tests.decks import deck_of

GOLDEN = sorted((Path(__file__).parent / "golden" / "decks").glob("*.md"))

PIECES = ["", "", "text", "# Head", "## Sub", "---", "----", " --- ", "^^^",
          "+++", "|||", "```", "~~~", "    code", "- item", "1. item",
          "![a](b.png)", "![a](b.png){left}", "<!-- reveal: lists -->",
          "title: x", "theme: tokyo"]


def _random_doc(rng: random.Random) -> str:
    body = "\n".join(rng.choice(PIECES) for _ in range(rng.randint(0, 40)))
    if rng.random() < 0.4:
        body = "---\ntitle: x\nlang: en\n---\n" + "\n" * rng.randint(0, 2) + body
    return body


def _documents():
    rng = random.Random(2)
    docs = [p.read_text(encoding="utf-8") for p in GOLDEN]
    docs += [_random_doc(rng) for _ in range(400)]
    return docs


# ── The same slides the splitter finds ───────────────────────────────────────

def test_the_slides_are_the_ones_the_splitter_finds():
    for text in _documents():
        deck = parse_deck(text)
        assert [s.source for s in deck.slides] == \
            split_slides(parse_frontmatter(text)[1]), repr(text)


def test_each_slide_is_found_where_it_is():
    for text in _documents():
        for s in parse_deck(text).slides:
            # The span starts at the beginning of the slide's first line, so
            # an indent there is in it, and the splitter's text is not.
            assert text[s.start:s.end].lstrip(" \t") == s.source, repr(text)
            assert s.start_line == text.count("\n", 0, s.start)


def test_the_settings_are_the_frontmatter():
    for text in _documents():
        assert parse_deck(text).meta == parse_frontmatter(text)[0]


# ── Words that appear twice (#15) ────────────────────────────────────────────

def test_a_title_repeated_in_the_settings_does_not_move_the_first_slide():
    # The old offsets searched for the body's text and found it in the
    # settings block first, so slide 1 was reported on line 1.
    text = "---\ntitle: Hello\n---\n\nHello\n"
    deck = parse_deck(text)
    assert [s.start_line for s in deck.slides] == [4]
    assert deck.offsets == [text.index("\n\nHello") + 2]


def test_a_repeated_slide_is_found_in_its_own_place():
    text = "# Same\n\n---\n\n# Same\n\n---\n\n# Same\n"
    assert [s.start_line for s in parse_deck(text).slides] == [0, 4, 8]


def test_a_right_column_that_repeats_the_left_is_found_after_the_split():
    slide = "same\n\n|||\n\nsame\n"
    at = right_column_start(slide)
    assert slide[at:] == "same\n"
    assert slide.count("\n", 0, at) == 4
    assert split_two_columns(slide) == ["same", "same"]


def test_a_two_column_slide_numbers_the_right_column_from_its_own_line():
    from presence.slides.html import deck_to_html
    text = "## T\n\nsame\n\n|||\n\nsame\n"
    html, _info = deck_to_html(parse_deck(text), "", None)
    lines = [int(n) for n in re.findall(r'data-src-line="(\d+)"', html)]
    assert 2 in lines and 6 in lines


# ── What each slide says ─────────────────────────────────────────────────────

def test_the_talk_takes_as_long_as_its_slides():
    for text in _documents():
        deck = parse_deck(text)
        for wpm in (80, 110, 180):
            per = [slide.timing(wpm) for slide in deck.slides]
            total = deck.timing(wpm)
            assert total.seconds == sum(t.seconds for t in per)
            assert total.words == sum(t.words for t in per)
            assert total.from_script == any(t.from_script for t in per)


def test_a_slide_knows_its_script_steps_and_title():
    deck = parse_deck("# One\n\n- a\n+++\n- b\n^^^\nsay it\n\n---\n\n## Two\n")
    one, two = deck.slides
    assert (one.title, one.notes, one.step_count) == ("One", "say it", 2)
    assert one.step_marker_lines == (3,)
    assert (two.title, two.has_notes, two.step_count) == ("Two", False, 1)
    assert deck.has_steps


def test_the_slide_at_a_position_owns_the_gap_after_it():
    text = "# A\n\n---\n\n# B\n"
    deck = parse_deck(text)
    assert [deck.slide_at(i) for i in (0, 4, text.index("# B"))] == [0, 0, 1]


def test_a_deck_made_of_split_slides_has_no_lines():
    deck = deck_of(["# A", "# B"], {"theme": "x"})
    assert [s.start_line for s in deck.slides] == [None, None]
    assert deck.meta == {"theme": "x"}


def test_dividers_are_the_lines_that_split_and_the_settings_fences():
    text = "---\ntheme: x\n---\n\n# A\n\n```\n---\n```\n\n---\n\n# B\n"
    deck = parse_deck(text)
    assert deck.settings_lines == (0, 2)
    assert sorted(deck.separator_lines) == [0, 2, 10]


@pytest.mark.parametrize("text", ["", "\n\n", "---\ntheme: x\n---\n"])
def test_a_document_with_no_slides_reads_as_no_slides(text):
    deck = parse_deck(text)
    assert deck.slides == ()
    assert deck.slide_at(0) == 0
