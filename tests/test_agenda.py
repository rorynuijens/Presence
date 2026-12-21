"""
test_agenda.py — The agenda slide (v1.8).

``<!-- agenda -->`` on a line of its own fills that place with the deck's
sections, read afresh on every build.  A section is a slide whose first
heading is a single ``#``; the cover and the agenda slide itself are not
sections.  The marker becomes a placeholder on its own line before the slide
is rendered, so no line after it moves.
"""

import re

import pytest

from presence.model import parse_deck
from presence.slides import agenda
from presence.slides.diagnostics import build_warnings
from presence.slides.html import deck_to_html

DECK = """# The talk

A subtitle

---

# Agenda

<!-- agenda -->

---

# Why it matters

Words.

---

## A detail

Not a section.

---

```
# not a heading, it is code
```

# What we found

---

# Next steps *now*

Words.
"""


def _slides(text: str, **kw) -> tuple[list[str], list[dict]]:
    html, info = deck_to_html(parse_deck(text), "", None, **kw)
    parts = re.split(r'(?=<div class="slide[ "])', html.split("<body>")[1])
    return [p for p in parts if p.startswith('<div class="slide')], info


def _items(frag: str) -> list[str]:
    ol = re.search(r'<ol class="agenda"[^>]*>(.*?)</ol>', frag, re.DOTALL)
    return re.findall(r"<li>(.*?)</li>", ol.group(1)) if ol else []


# ── What counts as a section ──────────────────────────────────────────────────

def test_sections_are_the_slides_headed_by_a_single_hash():
    assert parse_deck(DECK).sections == ("Why it matters", "What we found",
                                         "Next steps now")


def test_the_cover_is_not_a_section_but_a_first_slide_that_is_not_one_is():
    assert parse_deck("# Cover\n").sections == ()
    plain = "# Intro\n\n- a list, so not a cover\n\n---\n\n<!-- agenda -->\n"
    assert parse_deck(plain).sections == ("Intro",)


def test_a_slide_whose_first_heading_is_deeper_is_not_a_section():
    deck = parse_deck("x\n\n---\n\n## Two\n\n# Then one\n\n---\n\n# Three\n")
    assert deck.sections == ("Three",)


def test_a_heading_after_words_still_opens_a_section():
    assert parse_deck("x\n\n---\n\nWords first.\n\n# Late\n").sections == ("Late",)


def test_a_marker_inside_code_is_not_an_agenda():
    deck = parse_deck("x\n\n---\n\n# Code\n\n```\n<!-- agenda -->\n```\n")
    assert not any(s.has_agenda for s in deck.slides)
    assert deck.sections == ("Code",)


# ── The slide ────────────────────────────────────────────────────────────────

def test_the_agenda_lists_the_sections_in_order():
    slides, _ = _slides(DECK)
    assert _items(slides[1]) == ["Why it matters", "What we found",
                                 "Next steps now"]
    assert "&lt;!--" not in slides[1]


def test_the_list_follows_the_deck_as_it_changes():
    renamed = DECK.replace("# What we found", "# What we learnt")
    slides, _ = _slides(renamed)
    assert _items(slides[1])[1] == "What we learnt"


def test_titles_are_escaped():
    text = "x\n\n---\n\n<!-- agenda -->\n\n---\n\n# Fish & <chips>\n"
    slides, _ = _slides(text)
    assert _items(slides[1]) == ["Fish &amp; &lt;chips&gt;"]


def test_the_list_keeps_the_marker_s_line_for_the_fold():
    slides, _ = _slides(DECK)
    ol = re.search(r'<ol class="agenda"([^>]*)>', slides[1]).group(1)
    line = int(re.search(r'data-src-line="(\d+)"', ol).group(1))
    assert DECK.splitlines()[line].strip() == "<!-- agenda -->"


def test_a_marker_written_under_words_still_becomes_the_list():
    text = "x\n\n---\n\n# Plan\nToday:\n<!-- agenda -->\n\n---\n\n# One\n"
    slides, _ = _slides(text)
    assert _items(slides[1]) == ["One"]
    assert agenda._TOKEN not in slides[1]


def test_a_single_slide_render_lists_the_whole_deck():
    slides, _ = _slides(DECK, only_index=1)
    assert _items(slides[0]) == ["Why it matters", "What we found",
                                 "Next steps now"]


def test_two_agendas_both_list_the_sections_and_neither_is_one():
    text = DECK + "\n---\n\n# Recap\n\n<!-- agenda -->\n"
    slides, _ = _slides(text)
    assert _items(slides[1]) == _items(slides[-1])
    assert "Recap" not in _items(slides[1])


# ── Nothing to list ──────────────────────────────────────────────────────────

def test_an_agenda_with_nothing_to_list_says_so():
    text = "# Cover\n\n---\n\n# Agenda\n\n<!-- agenda -->\n\n---\n\n## Only deeper\n"
    slides, info = _slides(text)
    assert _items(slides[1]) == []
    assert agenda._TOKEN not in slides[1]
    assert build_warnings(info) == [
        "The agenda on slide 2 is empty: no slide after the cover starts "
        "with a single # heading."]


def test_a_deck_with_sections_gives_no_agenda_warning():
    _slides_, info = _slides(DECK)
    assert not any("agenda" in w for w in build_warnings(info))


@pytest.mark.parametrize("reveal", [False, True])
def test_the_rest_of_the_slide_is_untouched(reveal):
    text = "x\n\n---\n\n# Agenda\n\n<!-- agenda -->\n\n+++\n\nAfter.\n\n---\n\n# One\n"
    slides, _ = _slides(text, reveal=reveal)
    agenda_slides = [s for s in slides if 'class="agenda"' in s]
    assert agenda_slides and all("After." in s for s in agenda_slides)
