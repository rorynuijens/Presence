"""
A see-through accent is a colour whatever the accent is written as (#22).

The progress bar's track was ``{accent}33``: right for ``#rrggbb``, and for
anything else (``teal``, ``rgb(0, 128, 128)``, ``#abc``) a word no stylesheet
reads, so the track was dropped and the bar disappeared with it.  The
thumbnail index page did the same for its borders.
"""
import re

import pytest

from presence.slides import colours
from presence.slides.css import build_css
from presence.slides.themes import BUILTIN_THEMES, Theme


@pytest.mark.parametrize("accent, expected", [
    ("#0a3d62", "#0a3d6233"),
    ("#E17000", "#E1700033"),                   # written as given
    ("teal", "rgba(0, 128, 128, 0.2)"),
    ("rgb(0, 128, 128)", "rgba(0, 128, 128, 0.2)"),
    ("#abc", "rgba(170, 187, 204, 0.2)"),
    ("#0a3d6280", "rgba(10, 61, 98, 0.1)"),     # its own alpha, scaled
    ("rgba(0, 0, 0, 0.5)", "rgba(0, 0, 0, 0.1)"),
    ("not a colour", "transparent"),
])
def test_with_alpha_is_always_a_colour(accent, expected):
    out = colours.with_alpha(accent, 0x33 / 255)
    assert out == expected
    assert colours.is_colour(out)


def _track_background(css: str) -> str:
    rule = re.search(r"\.progress-bar-track \{(.*?)\}", css, re.DOTALL).group(1)
    return re.search(r"background:\s*([^;]+);", rule).group(1).strip()


@pytest.mark.parametrize("accent", ["teal", "rgb(0, 128, 128)", "#088",
                                    "#008080", "rebeccapurple"])
def test_the_progress_track_survives_any_accent(accent):
    theme = Theme(slug="t", name="T", accent=accent)
    track = _track_background(build_css(theme, 1280, 720, None))
    assert colours.is_colour(track), track


def test_built_in_themes_keep_their_track_exactly():
    # Golden output: every built-in accent is #rrggbb, written as it was.
    for theme in BUILTIN_THEMES.values():
        track = _track_background(build_css(theme, 1280, 720, None))
        assert track == f"{theme.accent}33"


def test_the_thumbnail_index_borders_are_colours_too(tmp_path):
    from presence.slides.thumbnails import build_thumbnail_index
    theme = Theme(slug="t", name="T", accent="teal")
    written = build_thumbnail_index([{"title": "One", "notes": "said"}],
                                    tmp_path / "talk.pdf", theme, {})
    page = written.read_text(encoding="utf-8")
    borders = re.findall(r"border-top:\s*0\.5px solid ([^;]+);", page)
    assert borders and all(colours.is_colour(b.strip()) for b in borders)
    assert "teal33" not in page and "teal44" not in page
