"""
image.py — One picture, beside the words or behind them.

Placement and size arrive as the ``--p-img-*`` measurements css_pictures.py
reads; ``data-img-fit`` and ``data-img-focal`` drive object-fit and
object-position there.  Nothing an arrangement depends on is written inline —
see :func:`_geometry` for why that matters.
"""

import html

from .content import (SlideContent, alt, fit_attr, focal_attr, opacity_var,
                      style_attr)


def render(slide: SlideContent) -> str:
    """The slide's one picture, where its plan or its writer put it."""
    image  = slide.images[0]
    layout = _placed(slide)
    size   = int(layout.get("size", "50"))
    # A panel at full width is a full-bleed picture however it was asked for,
    # and the markup says which arrangement it is rather than pointing at a
    # side the picture does not take.
    pos = "background" if size >= 100 else layout.get("position", "right")
    img_style, text_style = _geometry(pos, size, slide.height)
    # `full` means the slide *is* the picture.  The words are not rendered
    # rather than being hidden behind it, so nothing is left to select, to
    # read out of the PDF, or to overflow.
    words = "" if slide.plan.text_dropped else slide.words(
        1 - size / 100 if pos in ("left", "right") else 1)
    return (
        f'<div class="slide has-image"'
        f' data-img-pos="{html.escape(pos)}"'
        f'{fit_attr(layout)}{focal_attr(layout)}{slide.theme_attr()}>'
        f'  <div class="slide-image"{style_attr(img_style + opacity_var(layout))}>'
        f'    <img src="{slide.picture_src(image["src"], layout)}"'
        f'{_transform(layout)} alt="{alt(image)}">'
        f'  </div>'
        f'  <div class="slide-text"{style_attr(text_style)}>'
        f'    {words}'
        f'    {slide.number()}'
        f'  </div>'
        f'  {slide.progress()}'
        f'  {slide.logo()}'
        f'</div>'
    )


def _placed(slide: SlideContent) -> dict:
    """
    The picture's own appearance, in the place the plan gives it.

    What it looks like was resolved once, in image_attrs: AUTO_IMAGE_LAYOUT
    under whatever the writer pinned.  Where it goes is the plan's answer,
    which has already taken any pinned placement into account.
    """
    layout = dict(slide.images[0]["layout"])
    if slide.plan.size is not None:
        layout["size"] = slide.plan.size
    if slide.plan.position is not None:
        layout["position"] = slide.plan.position
    if slide.plan.kind == "bleed":
        # A picture with nothing to sit beside fills the slide.
        layout.update(position="background", size="100")
    return layout


def _geometry(pos: str, size: int, height: int) -> tuple[str, str]:
    """
    Return (img_style, text_style): what the panel *measured*, as custom
    properties, for the stylesheet to arrange with.

    Which edge the picture takes is already on the slide div as data-img-pos,
    and every rule that positions the panel is in css_pictures.py, keyed on
    it. Only the width layout.py chose has to be passed through, because it is
    a measurement — auto_size() reads it off the word count — and no stylesheet
    can arrive at it alone. Writing `width` here instead of `--p-img-size`
    would put the whole arrangement beyond a theme's reach: an inline style
    outranks every selector.

    The padding is given separately from the width because a percentage means
    different things on the two axes — CSS resolves a vertical padding against
    the container's *width* — so a top or bottom panel needs its own value in
    pixels to keep the text clear of the picture.
    """
    if pos == "background" or size >= 100:
        return "", ""
    if pos in ("left", "right"):
        return f"--p-img-size:{size}%;", f"--p-img-pad:{size}%;"
    if pos in ("top", "bottom"):
        return (f"--p-img-size:{size}%;",
                f"--p-img-pad:{int(height * size / 100)}px;")
    return "", ""


def _transform(layout: dict) -> str:
    """Zoom and mirroring, as a style attribute."""
    transforms = []
    zoom = layout.get("zoom", 100)
    if zoom != 100:
        transforms.append(f"scale({zoom / 100:.2f})")
    if layout.get("flip_h", False):
        transforms.append("scaleX(-1)")
    if layout.get("flip_v", False):
        transforms.append("scaleY(-1)")
    if not transforms:
        return ""
    origin = {
        "focal-top":    "center top",
        "focal-bottom": "center bottom",
    }.get(layout.get("focal", "focal-center"), "center center")
    return style_attr(f"transform:{' '.join(transforms)};"
                      f"transform-origin:{origin}")
