"""
lighter.py — Photos in the PDF no larger than a screen can show.

WeasyPrint copies a picture into the PDF as it is, so five photos straight
from a camera made a file of 30 MB.  Each is made as large as it needs to be
on a 4K screen, twice over, so that there is something to zoom in on
(decision 0024).  The original is never touched.

This is done after the slides are laid out, because only then is it known how
large a picture is shown, and because its own size can matter to the layout.

Shrinking a photo takes longer than copying it.  A window keeps what was made
in its cache folder, for the next build.
"""
from __future__ import annotations

import hashlib
import io
import logging
import math
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from .files import write_file
from .live import screen_copy
from .pagination import walk_boxes
from .utils import open_picture
from .worker import report

log = logging.getLogger(__name__)

#: The screen a picture has to look sharp on, and how far one can zoom in.
SCREEN = (3840, 2160)
ZOOM = 2

#: How many are made at once.  A camera's picture takes 100 MB or so unpacked.
_AT_ONCE = 2

#: As WeasyPrint calls them.  Not a printer's inks, which come in two kinds.
_MODES = ("RGB", "RGBA", "L", "LA")


def lighten(document: Any, keep_in: Path | None = None) -> None:
    """
    Make the pictures of the laid-out *document* no larger than they need be.

    What is made is kept in the folder *keep_in*, and used from there the next
    time.  What the document no longer needs is removed from it.

    A deck with large photos is better than none, so nothing is raised.
    """
    try:
        _lighten(document, keep_in)
    except Exception:
        log.warning("Could not make the photos smaller", exc_info=True)


def _lighten(document: Any, keep_in: Path | None) -> None:
    wanted: dict[int, tuple[Any, float, int]] = {}
    for number, page in enumerate(document.pages):
        sharp = ZOOM * min(SCREEN[0] / page.width, SCREEN[1] / page.height)
        for picture, width, height in _pictures_on(page):
            if picture.mode not in _MODES or not (picture.width and picture.height):
                continue
            scale = sharp * max(width / picture.width, height / picture.height)
            _same, before, first = wanted.get(id(picture), (picture, 0.0, number))
            wanted[id(picture)] = picture, max(scale, before), first

    # From here on by thread, two pictures at a time.
    large = [(picture, scale, first) for picture, scale, first in wanted.values()
             if scale < 1]
    used = set()
    if large:
        with ThreadPoolExecutor(_AT_ONCE) as pool:
            used = set(pool.map(
                lambda one: _shrink(one[0], one[1], one[2], keep_in), large))
    if keep_in is not None and keep_in.is_dir():
        for old in keep_in.iterdir():
            if old.name not in used:
                old.unlink(missing_ok=True)


def _pictures_on(page: Any) -> Iterator[tuple[Any, float, float]]:
    """Each picture *page* shows, and how large, in the page's own measure."""
    from weasyprint.images import RasterImage
    from weasyprint.layout.replaced import replacedbox_layout

    for box in walk_boxes(page._page_box):
        picture = getattr(box, "replacement", None)
        if isinstance(picture, RasterImage):
            width, height, _x, _y = replacedbox_layout(box)
            yield picture, width, height
        background = getattr(box, "background", None)
        for layer in background.layers if background else ():
            if isinstance(layer.image, RasterImage):
                yield layer.image, *layer.size


def _shrink(picture: Any, scale: float, page: int,
            keep_in: Path | None) -> str:
    """
    Make *picture* *scale* times its size, unless that gains nothing.

    Returns the name of the file it is kept in.
    """
    report("page", page)
    data = picture.image_data.data
    box = (math.ceil(picture.width * scale), math.ceil(picture.height * scale))
    name = f"{hashlib.sha256(data).hexdigest()[:32]}-{box[0]}x{box[1]}"
    kept = keep_in / name if keep_in is not None else None
    try:
        body = kept.read_bytes() if kept is not None else None
    except OSError:
        body = None
    if body is None:
        copy = screen_copy(data, box, lossless=picture.format == "PNG")
        # An empty file says that the picture is best left as it is.
        body = copy[0] if copy is not None and len(copy[0]) < len(data) else b""
        if kept is not None and keep_in is not None:
            try:
                keep_in.mkdir(exist_ok=True)
                write_file(kept, body, sync=False)
            except OSError as e:
                log.debug("Could not keep %s: %s", name, e)
    if body:
        _replace(picture, body)
    return name


def _replace(picture: Any, body: bytes) -> None:
    """Have WeasyPrint write *body* where it would have written *picture*."""
    with open_picture(io.BytesIO(body)) as made:
        if made.mode != picture.mode or made.format != picture.format:
            return
        size = made.size
    picture.image_data = picture.cache_image_data(body)
    picture.width, picture.height = size
