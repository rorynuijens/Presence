"""
test_css_pinned.py — A slide pinned to dark or light can be read.

``theme: light`` did nothing in a dark theme, and code on a ``theme: dark``
slide of a light theme was white on light grey.
"""

import dataclasses
import re

import pytest

from presence.slides.colours import contrast_ratio
from presence.slides.css import build_css
from presence.slides.css_pinned import pinned_rules
from presence.slides.renderer import render_slide_content
from presence.slides.themes import BUILTIN_THEMES, Theme


def _facts(theme: Theme, side: str) -> dict[str, str]:
    """What the slide's own rule sets, over what the theme sets."""
    rule = re.search(rf'\.slide\[data-p-theme="{side}"\] \{{\n(.*?)\n\}}',
                     pinned_rules(theme), re.S)
    facts = {"--p-code-bg": theme.code_bg, "--p-accent": theme.accent,
             "--p-heading": theme.resolved_heading_color}
    for line in rule[1].splitlines():
        name, value = line.strip().rstrip(";").split(": ")
        facts[name] = value
    return facts


@pytest.mark.parametrize("side", ["dark", "light"])
@pytest.mark.parametrize("name", ["light", "dark"])
def test_words_and_code_can_be_read(name, side):
    facts = _facts(BUILTIN_THEMES[name], side)

    assert contrast_ratio(facts["color"], facts["background"]) >= 4.5
    assert contrast_ratio(facts["color"], facts["--p-code-bg"]) >= 4.5
    # Headings and bold are large; 3:1 is what large text needs.
    assert contrast_ratio(facts["--p-heading"], facts["background"]) >= 3
    assert contrast_ratio(facts["--p-accent"], facts["background"]) >= 3


@pytest.mark.parametrize("name", ["light", "dark"])
def test_dark_is_dark_and_light_is_light(name):
    theme = BUILTIN_THEMES[name]

    assert contrast_ratio("#ffffff", _facts(theme, "dark")["background"]) > 10
    assert contrast_ratio("#000000", _facts(theme, "light")["background"]) > 10


def test_a_light_cover_has_dark_words():
    facts = _facts(BUILTIN_THEMES["light"], "light")

    assert contrast_ratio(facts["--p-title-fg"], facts["background"]) >= 4.5


def test_the_themes_own_code_colours_stay_where_they_fit():
    # A light theme with dark code, as some have.
    theme = dataclasses.replace(BUILTIN_THEMES["light"], code_bg="#14373c",
                                pygments_style="nord")

    rules = pinned_rules(theme)

    assert ".highlight" not in rules
    assert "--p-code-bg" not in rules


def test_a_deck_colour_still_outranks_it():
    css = build_css(BUILTIN_THEMES["dark"], 1280, 720, None)

    assert css.index(".slide[data-background]") > css.rindex("data-p-theme")


def test_crossed_out_words():
    assert "<s>gone</s>" in render_slide_content("It is ~~gone~~ now.")
    assert "<s>" not in render_slide_content("About ~5 and `~~code~~`.")
