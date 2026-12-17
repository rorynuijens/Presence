"""
test_frontmatter_mapping.py — Only a set of settings counts as frontmatter.

A deck that opens with ``---`` is not always opening a frontmatter block.
``---\\n# Slide one\\n---`` is a slide with a heading, and YAML reads that
heading as a comment, so the slide used to vanish into an empty block of
settings.  ``---\\ntheme\\n---`` made YAML return a string, and the build died
on a TypeError.  The rule now: a block is frontmatter only when YAML reads it
as ``key: value`` pairs.  Anything else stays in the deck, as written.
"""

import pytest

from presence.slides.frontmatter import (frontmatter_span, parse_frontmatter,
                                         raw_frontmatter, set_frontmatter_value)
from presence.slides.splitter import split_slides


@pytest.mark.parametrize("text", [
    "---\n# Slide one\n---\n\n# Slide two\n",        # only a YAML comment
    "---\ntheme\n---\n\n# Hi\n",                      # a bare word
    "---\n- one\n- two\n---\n\n# Hi\n",               # a list
    "---\n42\n---\n\n# Hi\n",                         # a number
    "---\ntitle: [unclosed\n---\n\n# Hi\n",           # YAML that does not parse
])
def test_a_block_that_is_not_settings_is_left_in_the_deck(text):
    meta, body = parse_frontmatter(text)
    assert meta == {}
    assert body == text
    assert frontmatter_span(text) is None
    assert raw_frontmatter(text) == ""
    assert set_frontmatter_value(text, "theme", "dark") is None


def test_the_heading_that_used_to_vanish_is_a_slide():
    text = "---\n# Slide one\n---\n\n# Slide two\n"
    _meta, body = parse_frontmatter(text)
    slides = split_slides(body)
    # The opening --- stays with it, and the slide renders as the deck's
    # cover, headed "Slide one" (checked by eye).
    assert len(slides) == 2
    assert "# Slide one" in slides[0]


def test_real_frontmatter_still_parses():
    meta, body = parse_frontmatter("---\ntheme: dark\nratio: 16:9\n---\n\n# Hi\n")
    assert meta == {"theme": "dark", "ratio": "16:9"}
    assert body == "# Hi\n"


@pytest.mark.parametrize("text", [
    "---\ntheme\n---\n\n# Hi\n",
    "---\n- one\n---\n\n# Hi\n",
    "---\n42\n---\n\n# Hi\n",
])
def test_the_build_no_longer_crashes(tmp_path, text):
    pytest.importorskip("weasyprint")
    from presence.slides.convert import convert
    md = tmp_path / "talk.md"
    md.write_text(text)
    convert(md, tmp_path / "talk.pdf", "light", "16:9", None, False)
    assert (tmp_path / "talk.pdf").is_file()
