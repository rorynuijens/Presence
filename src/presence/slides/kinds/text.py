"""
text.py — A slide of words, in one column or two.
"""

from ..renderer import render_slide_content
from ..splitter import right_column_start, split_two_columns
from .content import SlideContent


def render(slide: SlideContent) -> str:
    """The words, split at a ``|||`` when there is one."""
    return (
        f'<div class="slide"{slide.theme_attr()}>'
        f'{_two_columns(slide) or slide.words()}'
        f'{slide.number()}'
        f'{slide.progress()}'
        f'{slide.logo()}'
        f'</div>'
    )


def _two_columns(slide: SlideContent) -> str:
    """Both columns, or nothing for a slide that has one."""
    cols = split_two_columns(slide.markdown)
    if not cols:
        return ""
    # The right column starts after the ||| line, so its blocks are numbered
    # from there rather than claiming the left column's lines.
    right_offset = None
    if slide.line_offset is not None and cols[1]:
        marker = right_column_start(slide.markdown)
        if marker is not None:
            right_offset = (slide.line_offset
                            + slide.markdown.count("\n", 0, marker))
    return (
        '<div class="two-col">'
        f'<div class="col">{_column(slide, cols[0], slide.line_offset)}</div>'
        f'<div class="col">{_column(slide, cols[1], right_offset)}</div>'
        '</div>'
    )


def _column(slide: SlideContent, words: str, line_offset: int | None) -> str:
    """What is in one of the columns."""
    return render_slide_content(words, line_offset, slide.room(0.48), slide.lang)
