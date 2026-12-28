"""
theme_sample.py — The slides a theme is shown on.

A theme's picture, in the chooser and in the theme editor, is a real slide of
a small deck, drawn by the code that draws the strip.  So a theme looks here
as it will in a deck, its own arrangement included.  Nothing outside the
themes folders is loaded.  No GTK.
"""

from __future__ import annotations

from ..model import parse_deck
from .css import build_css
from .html import deck_to_html
from .live import LiveProcess, LiveRenderer
from .sources import SourcePolicy
from .theme_loader import theme_roots
from .render_context import DEFAULT_RATIO
from .themes import ASPECT_RATIOS, Theme

#: Which slide of the sample shows what.
TITLE, CONTENT, CALLOUTS = range(3)

_SAMPLE = """\
---
author: Author
date: Date
---

# Presentation title

## A subtitle or tagline

---

## Slide heading

Body text with **bold**, *italic* and `code`.

- First bullet point
- Second bullet point

> A quote that is worth a second look.

---

## Callout types

> [!tip]
> Tip: a useful hint.

> [!info]
> Info: good to know.

> [!warning]
> Warning: take care.

> [!danger]
> Danger: do not do this.
"""


def sample_css(theme: Theme, ratio: str, custom_css: str | None = None) -> str:
    """
    The stylesheet the sample is drawn with.

    *custom_css* stands in for the theme's own stylesheet on disk, for one
    that is still being written.
    """
    return build_css(theme, *_size(ratio), None, custom_css=custom_css)


def draw_sample(css: str, ratio: str, index: int, width_px: int,
                live: LiveProcess | LiveRenderer | None = None) -> bytes:
    """
    Slide *index* of the sample as a PNG, *width_px* wide.

    *live* remembers the parsed stylesheet from one drawing to the next.  A
    theme can come from anyone, so without one the slide is drawn in a process
    of its own, which is ended if it gets stuck (decision 0033).
    """
    size = _size(ratio)
    sources = SourcePolicy(None, extra_roots=theme_roots(), local_anywhere=False)
    html, _info = deck_to_html(parse_deck(_SAMPLE), "", None,
                               width=size[0], height=size[1],
                               only_index=index, sources=sources)
    drawer = live or LiveProcess()
    try:
        png, _fold = drawer.render(html, css, "", sources, size, width_px)
    finally:
        if live is None:
            drawer.forget()
    return png


def _size(ratio: str) -> tuple[int, int]:
    return ASPECT_RATIOS.get(ratio) or ASPECT_RATIOS[DEFAULT_RATIO]
