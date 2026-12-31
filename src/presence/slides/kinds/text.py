"""
text.py — A slide of words, in one column or two.
"""

from .content import SlideContent


def render(slide: SlideContent) -> str:
    """The words, and nothing beside them."""
    return (
        f'<div class="slide"{slide.theme_attr()}>'
        f'{slide.words()}'
        f'{slide.number()}'
        f'{slide.progress()}'
        f'{slide.logo()}'
        f'</div>'
    )
