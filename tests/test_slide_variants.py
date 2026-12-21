"""
test_slide_variants.py — Slide variants, the footer and the slide number (v1.7).

``<!-- class: quote -->`` names a variant a theme can style, as data-class.
``<!-- background: #0a3d62 -->`` paints one slide, with a colour checked by
slides/colours.py and handed to the stylesheet as --p-slide-bg.  ``footer:``
in the frontmatter runs along every slide but the cover, and
``<!-- number: off -->`` takes one slide's number away without changing
anyone else's.  All four are applied where the slide's stamps are, so they
hold in every layout.
"""

import re

import pytest

from presence.model import parse_deck
from presence.slides.css import build_css
from presence.slides.diagnostics import build_warnings
from presence.slides.html import deck_to_html
from presence.slides.themes import BUILTIN_THEMES


def _slides(text: str, **kw) -> tuple[list[str], list[dict]]:
    html, info = deck_to_html(parse_deck(text), "", None, **kw)
    # Each slide div up to the next one.
    parts = re.split(r'(?=<div class="slide[ "])', html.split("<body>")[1])
    return [p for p in parts if p.startswith('<div class="slide')], info


def _open_tag(frag: str) -> str:
    return frag[:frag.index(">") + 1]


# ── class ────────────────────────────────────────────────────────────────────

def test_a_class_is_published_for_a_theme_to_style():
    (slide,), _ = _slides("<!-- class: quote wide -->\n\n> Words.\n")
    assert 'data-class="quote wide"' in _open_tag(slide)


def test_only_plain_names_make_it_into_the_class():
    (slide,), _ = _slides('<!-- class: ok "><img src=x> 9bad -->\n\nText\n')
    tag = _open_tag(slide)
    assert 'data-class="ok"' in tag
    assert "img" not in tag and "9bad" not in tag


def test_a_slide_with_no_class_carries_no_attribute():
    (slide,), _ = _slides("Text\n")
    assert "data-class" not in slide


# ── background ───────────────────────────────────────────────────────────────

@pytest.mark.parametrize("value, written", [
    ("#0a3d62", "#0a3d62"), ("navy", "navy"), (" rgb(1, 2, 3) ", "rgb(1, 2, 3)"),
])
def test_a_background_colour_is_handed_to_the_stylesheet(value, written):
    (slide,), info = _slides(f"<!-- background: {value} -->\n\nText\n")
    tag = _open_tag(slide)
    assert "data-background" in tag
    assert f'style="--p-slide-bg:{written}"' in tag
    assert "bad_background" not in info[0]


@pytest.mark.parametrize("value", ["bleu", "red; } .slide { display: none",
                                   '#fff" onload="x', "url(evil.png)"])
def test_a_background_that_is_not_a_colour_is_refused_and_said(value):
    (slide,), info = _slides(f"<!-- background: {value} -->\n\nText\n")
    assert "data-background" not in slide and "--p-slide-bg" not in slide
    assert info[0]["bad_background"] == value
    assert any("not a colour" in w for w in build_warnings(info))


def test_the_stylesheet_paints_the_background_after_the_covers_and_overrides():
    css = build_css(BUILTIN_THEMES["light"], 1280, 720, None)
    rule = css.index(".slide[data-background]")
    assert "background: var(--p-slide-bg)" in css[rule:rule + 80]
    assert rule > css.index(".slide.title-slide {")
    assert rule > css.index('.slide[data-p-theme="dark"]')


def test_a_cover_can_have_its_own_background_too():
    deck = "# Cover\n\n<!-- background: #112233 -->\n\n---\n\n## Two\n"
    cover, _two = _slides(deck)[0]
    assert "title-slide" in _open_tag(cover)
    assert "--p-slide-bg:#112233" in _open_tag(cover)


# ── footer ───────────────────────────────────────────────────────────────────

DECK = """---
footer: Harbour talk & <friends>
---

# Cover

---

## Two

---

<!-- number: off -->

## Three

---

## Four
"""


def test_the_footer_is_on_every_slide_but_the_cover_and_escaped():
    slides, _ = _slides(DECK)
    footers = [re.findall(r'<div class="slide-footer">([^<]*)</div>', s)
               for s in slides]
    assert footers == [[], *[["Harbour talk &amp; &lt;friends&gt;"]] * 3]


def test_no_footer_key_means_no_footer():
    slides, _ = _slides("# Cover\n\n---\n\n## Two\n")
    assert all("slide-footer" not in s for s in slides)


def test_the_footer_rides_on_every_reveal_step():
    slides, _ = _slides("---\nfooter: F\n---\n\n## One\n\n- a\n+++\n- b\n",
                        reveal=True)
    assert len(slides) == 2
    assert all('<div class="slide-footer">F</div>' in s for s in slides)


# ── number: off ──────────────────────────────────────────────────────────────

def test_number_off_takes_one_number_away_and_leaves_the_count_alone():
    slides, _ = _slides(DECK)
    numbers = [re.findall(r'<div class="slide-number">([^<]*)</div>', s)
               for s in slides]
    assert numbers == [[], ["1 / 3"], [], ["3 / 3"]]
    # The progress bar still says how far along the talk is.
    assert "progress-bar-fill" in slides[2]


# ── Every layout ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("body", [
    "## Words\n\nJust text.\n",
    "## Beside\n\nText beside a picture.\n\n![a](a.png)\n",
    "![a](a.png)\n",                                       # bleed
    "## Gallery\n\n![a](a.png)\n![b](b.png)\n![c](c.png)\n",
    "## Left\n\n|||\n\n## Right\n",
])
def test_variants_footer_and_number_hold_in_every_layout(body):
    text = ("---\nfooter: F\n---\n\n# Cover\n\n---\n\n"
            "<!-- class: quote -->\n<!-- background: navy -->\n"
            "<!-- number: off -->\n\n" + body)
    _cover, slide = _slides(text)[0]
    tag = _open_tag(slide)
    assert 'data-class="quote"' in tag and "--p-slide-bg:navy" in tag
    assert '<div class="slide-footer">F</div>' in slide
    assert "slide-number" not in slide
