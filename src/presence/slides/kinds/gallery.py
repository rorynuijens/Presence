"""
gallery.py — Any number of pictures in a grid, with any words above them.

The only arrangement that can hold an arbitrary number of pictures, so no
picture on a slide is ever dropped.
"""

from ..layout import AUTO_IMAGE_LAYOUT, cell_fit, shape_of
from ..utils import image_aspect
from .content import (SlideContent, alt, focal_attr, opacity_var, safe_src,
                      style_attr)


def render(slide: SlideContent) -> str:
    """Every picture on the slide, each in a cell of its own."""
    plan  = slide.plan
    words = slide.words()

    # Geometry first: the cells need their own size before they can be asked
    # whether cropping suits the picture in them.
    #
    # .slide reserves 8% of the width each side, 8% above and 11% below.
    # Text, when there is any, takes a quarter of the remaining height. Rows
    # must end up definite: an image at height:100% inside an indefinite row
    # collapses, and WeasyPrint then renders the whole grid empty.
    count     = len(slide.images)
    gap       = int(slide.height * 0.025)
    content_w = slide.width * (1 - 0.16)
    content_h = slide.height * (1 - 0.08 - 0.11)
    cell_w    = (content_w - gap * (plan.columns - 1)) / plan.columns
    tracks    = count + sum(1 for i in range(count) if (i + 1) in plan.spans)
    rows      = max(1, -(-tracks // plan.columns))
    reserved  = content_h * 0.24 if words else 0
    row_h     = max(40, int((content_h - reserved - gap * (rows - 1)) / rows))

    cells = []
    for number, image in enumerate(slide.images, start=1):
        wide = number in plan.spans
        width = cell_w * 2 + gap if wide else cell_w
        cells.append(_cell(slide, image, wide, width / row_h))

    # The grid's shape is measured — the row height especially, which must
    # end up definite — so it is published for the stylesheet to build the
    # tracks from rather than written onto the element as the tracks
    # themselves.
    style = (f"--p-gallery-columns: repeat({plan.columns}, 1fr);"
             f"--p-gallery-row: {row_h}px;")
    words_html = f'<div class="gallery-text">{words}</div>' if words else ""
    return (
        f'<div class="slide has-gallery"{slide.theme_attr()}>'
        f'{words_html}'
        f'<div class="gallery" style="{style}">{"".join(cells)}</div>'
        f'{slide.number()}'
        f'{slide.progress()}'
        f'{slide.logo()}'
        f'</div>'
    )


def _cell(slide: SlideContent, image: dict, wide: bool, shape: float) -> str:
    """
    One picture in a cell *shape* times as wide as it is tall.

    The cell carries its own facts: what shape the picture is, and whether
    that shape fits its cell closely enough to be cropped.  The slide's
    data-shapes cannot address one cell; object-fit itself is set from
    data-fit in css_pictures.py.
    """
    src    = image.get("src", "")
    layout = image.get("layout") or AUTO_IMAGE_LAYOUT
    aspect = image_aspect(safe_src(src), slide.base_url)
    # The grid measures a fit for every cell, and a picture that pinned one
    # says so instead: the writer is answering the same question the
    # measurement answers, about the one cell they were looking at.
    fit  = (image.get("attrs") or {}).get("fit") or cell_fit(aspect, shape)
    span = ' data-span="2"' if wide else ""
    return (
        f'<div class="gallery-cell"{span}'
        f' data-shape="{shape_of(aspect)}" data-fit="{fit}"'
        f'{focal_attr(layout)}{style_attr(opacity_var(layout))}>'
        f'<img src="{slide.picture_src(src, layout)}" alt="{alt(image)}">'
        f'</div>'
    )
