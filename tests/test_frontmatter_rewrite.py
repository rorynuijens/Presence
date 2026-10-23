"""
test_frontmatter_rewrite.py — Changing one frontmatter value changes nothing else.

The inspector writes a deck's theme and ratio into its frontmatter.  It used
to find the block in a copy of the text with the leading blank lines removed,
and then cut the real text at that length.  A deck that began with a blank
line came back as ``---\\ntheme: dark\\n----`` with a stray "-" bullet on its
first slide.  Every rewrite now goes through the block's own position in the
original text, so the only bytes that change are the value's.
"""

import pytest

from presence.slides.frontmatter import (frontmatter_span, parse_frontmatter,
                                         raw_frontmatter, set_frontmatter_value)


def _only_the_value_changed(before: str, after: str, old: str, new: str) -> None:
    assert after == before.replace(old, new, 1)


@pytest.mark.parametrize("lead", ["", "\n", "\n\n", "  \n\t\n"])
def test_leading_blank_lines_survive(lead):
    before = f"{lead}---\ntheme: light\n---\n\n# Slide one\n"
    after = set_frontmatter_value(before, "theme", "dark")

    _only_the_value_changed(before, after, "theme: light", "theme: dark")
    meta, body = parse_frontmatter(after)
    assert meta["theme"] == "dark"
    assert body.startswith("# Slide one")


def test_the_reported_corruption_is_gone():
    """The exact case from the audit: one blank line, then a theme change."""
    after = set_frontmatter_value("\n---\ntheme: light\n---\n# A\n", "theme", "dark")

    assert "----" not in after
    assert after == "\n---\ntheme: dark\n---\n# A\n"


def test_windows_line_endings_are_kept():
    before = "---\r\ntitle: Talk\r\ntheme: light\r\n---\r\n\r\n# A\r\n"
    after = set_frontmatter_value(before, "theme", "dark")

    _only_the_value_changed(before, after, "light", "dark")
    assert "\r\n" in after and "dark\r\n" in after


def test_trailing_spaces_after_the_value_are_kept():
    before = "---\ntheme: light   \nratio: 16:9\n---\n# A\n"
    after = set_frontmatter_value(before, "theme", "dark")

    _only_the_value_changed(before, after, "light", "dark")


@pytest.mark.parametrize("quote", ['"', "'"])
def test_quotes_around_the_value_are_kept(quote):
    before = f"---\nratio: {quote}16:9{quote}\n---\n# A\n"
    after = set_frontmatter_value(before, "ratio", "4:3")

    _only_the_value_changed(before, after, "16:9", "4:3")
    assert parse_frontmatter(after)[0]["ratio"] == "4:3"


def test_the_same_value_is_no_change():
    assert set_frontmatter_value("---\ntheme: dark\n---\n# A", "theme", "dark") is None
    assert set_frontmatter_value('---\ntheme: "dark"\n---\n# A', "theme", "dark") is None


def test_a_key_the_deck_does_not_pin_is_not_added():
    assert set_frontmatter_value("---\ntitle: x\n---\n# A", "theme", "dark") is None


def test_a_deck_without_frontmatter_is_left_alone():
    assert set_frontmatter_value("# A\n\ntheme: light\n", "theme", "dark") is None


def test_a_key_further_down_the_body_is_never_touched():
    before = "---\ntheme: light\n---\n\n# A\n\ntheme: light\n"
    after = set_frontmatter_value(before, "theme", "dark")

    assert after.endswith("\n\ntheme: light\n")


def test_the_span_is_the_block_itself():
    text = "\n\n---\ntitle: x\n---\n# A"
    start, end = frontmatter_span(text)

    assert text[start:end] == "---\ntitle: x\n---"
    assert raw_frontmatter(text) == "---\ntitle: x\n---"
