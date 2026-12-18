"""
test_spellscope.py — What a spell checker is told to leave alone.

Checked against the characters themselves rather than counts of ranges: a
range that is one off underlines a word in the prose or skips the end of one,
and neither shows up in "found 3 ranges".
"""

import pytest

from presence.slides.spellscope import (DEFAULT_LANGUAGE, language_of,
                                        unchecked_ranges)


def skipped(text: str) -> list:
    return [text[a:b] for a, b in unchecked_ranges(text)]


def test_plain_prose_has_nothing_to_skip():
    assert unchecked_ranges("# A title\n\nSome ordinary words.\n\n---\n\nMore.\n") == []


def test_frontmatter_is_skipped_whole_and_the_slides_after_it_are_not():
    text = "---\ntheme: tokyo\nlang: tr\n---\n\n# Merhaba\n"
    assert skipped(text) == ["---\ntheme: tokyo\nlang: tr\n---"]


def test_a_separator_that_is_not_frontmatter_is_not_skipped():
    assert unchecked_ranges("# One\n\n---\n\n# Two\n") == []


def test_a_fenced_block_is_skipped_through_its_closing_fence():
    text = "before\n\n```python\ndef frobnicate(): pass\n```\n\nafter\n"
    assert skipped(text) == ["```python\ndef frobnicate(): pass\n```\n"]


def test_a_separator_inside_a_fence_does_not_end_it():
    text = "```\nxyzzy\n---\nplugh\n```\nreal words\n"
    got = skipped(text)
    assert got == ["```\nxyzzy\n---\nplugh\n```\n"]
    assert "real words" not in "".join(got)


def test_a_tilde_fence_and_a_longer_fence_work():
    assert skipped("~~~\nqwxz\n~~~\nok\n") == ["~~~\nqwxz\n~~~\n"]
    assert skipped("````\n```\nqwxz\n```\n````\nok\n") == ["````\n```\nqwxz\n```\n````\n"]


def test_an_unclosed_fence_runs_to_the_end_as_the_renderer_reads_it():
    text = "words\n```\nqwxz\nmore qwxz"
    assert skipped(text) == ["```\nqwxz\nmore qwxz"]


def test_inline_code_is_skipped_and_its_neighbours_are_not():
    text = "call `frobnicate()` now"
    assert skipped(text) == ["`frobnicate()`"]


def test_a_double_backtick_span_may_hold_a_backtick():
    assert skipped("use ``a ` b`` here") == ["``a ` b``"]


def test_a_picture_keeps_its_description_checked_but_not_its_file_or_attributes():
    text = "![a red barn](assets/barn-photo.jpg){background contain sepia}"
    assert skipped(text) == ["(assets/barn-photo.jpg){background contain sepia}"]


def test_a_picture_without_attributes():
    assert skipped("![a barn](barn.jpg) text") == ["(barn.jpg)"]


def test_a_link_address_is_skipped_but_its_text_is_not():
    assert skipped("see [the docs](https://example.org/dokumentation) here") \
        == ["https://example.org/dokumentation"]


def test_a_bare_url_and_an_autolink_are_skipped():
    text = "go to https://example.org/qwxz or <https://example.org/plugh> now"
    assert skipped(text) == ["https://example.org/qwxz", "<https://example.org/plugh>"]


def test_a_slide_directive_comment_is_skipped():
    assert skipped("<!-- reveal: lists -->\n# Title") == ["<!-- reveal: lists -->"]


def test_markup_inside_inline_code_is_code_not_a_picture():
    text = "write `![x](y.png)` to add one"
    assert skipped(text) == ["`![x](y.png)`"]


def test_ranges_are_sorted_and_never_overlap():
    text = ("---\nlang: de\n---\n\n`a` and ![d](p.png){left}\n\n```\nx\n```\n"
            "[l](https://e.org) <!-- c -->\n")
    ranges = unchecked_ranges(text)
    assert ranges == sorted(ranges)
    for (a0, a1), (b0, b1) in zip(ranges, ranges[1:]):
        assert a1 < b0


def test_offsets_count_code_points_not_bytes():
    text = "Çay ve şeker `kod` var"
    assert skipped(text) == ["`kod`"]


def test_crlf_documents_are_read_the_same_way():
    text = "intro\r\n```\r\nqwxz\r\n```\r\nafter\r\n"
    assert skipped(text) == ["```\r\nqwxz\r\n```\r\n"]


# ── Language ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("front,expected", [
    ("lang: tr", "tr"),
    ("lang: en-GB", "en_GB"),
    ("lang: pt_BR", "pt_BR"),
    ("lang: ' nl '", "nl"),
    ("theme: tokyo", DEFAULT_LANGUAGE),
    ("lang: 12", DEFAULT_LANGUAGE),
    ("lang: [tr, en]", DEFAULT_LANGUAGE),
    ("lang: not a language", DEFAULT_LANGUAGE),
    ("lang: ../../etc", DEFAULT_LANGUAGE),
])
def test_language_comes_from_the_frontmatter(front, expected):
    assert language_of(f"---\n{front}\n---\n\n# Hi\n") == expected


def test_no_frontmatter_means_the_default_language():
    assert language_of("# Hi\n") == DEFAULT_LANGUAGE
