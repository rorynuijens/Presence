"""
title.py — The cover.
"""

import html

from .content import SlideContent


def render(slide: SlideContent) -> str:
    """The deck's title, with its author and date under it."""
    meta_parts = [html.escape(str(slide.meta[key])) for key in ("author", "date")
                  if slide.meta.get(key)]
    meta_html = (f'<p class="title-meta">{" · ".join(meta_parts)}</p>'
                 if meta_parts else "")
    return (
        f'<div class="slide title-slide">'
        f'{slide.words()}'
        f'{meta_html}'
        f'{slide.logo()}'
        f'</div>'
    )
