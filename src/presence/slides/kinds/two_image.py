"""
two_image.py — Two portraits either side of the words.
"""

from ..layout import PAIR_SIZE
from .content import SlideContent, alt, fit_attr, focal_attr, opacity_var


def render(slide: SlideContent) -> str:
    """
    The first picture on the left, the second on the right.

    Those places are the plan's answer; each picture's treatment is its own.
    Only the widths are measured here: where the panels sit is in
    css_pictures.py, keyed on data-split.
    """
    return (
        f'<div class="slide has-two-images" data-split="h"{slide.theme_attr()}>'
        f'{_panel(slide, slide.images[0], "a")}'
        f'{_panel(slide, slide.images[1], "b")}'
        f'  <div class="slide-text" style="--p-img-pad-a:{PAIR_SIZE}%;'
        f'--p-img-pad-b:{PAIR_SIZE}%;">'
        f'    {slide.words(0.4)}'
        f'    {slide.number()}'
        f'  </div>'
        f'  {slide.progress()}'
        f'  {slide.logo()}'
        f'</div>'
    )


def _panel(slide: SlideContent, image: dict, side: str) -> str:
    """
    One picture and its panel.

    Fit and alignment reach the panel as attributes, exactly as they do on a
    lone picture, so a theme keys off the same names in both layouts.
    """
    layout = image["layout"]
    return (
        f'  <div class="slide-image-{side}"{fit_attr(layout)}{focal_attr(layout)}'
        f' style="--p-img-size:{PAIR_SIZE}%;{opacity_var(layout)}">'
        f'    <img src="{slide.picture_src(image["src"], layout)}"'
        f' alt="{alt(image)}">'
        f'  </div>'
    )
