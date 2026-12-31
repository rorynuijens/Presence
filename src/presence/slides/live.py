"""
live.py — One slide, laid out and drawn for the strip, without doing twice
what was done for the last keystroke.

Three things are kept between renders (decision 0001):

*  **The parsed stylesheet.**  It used to travel inside the page, so
   WeasyPrint read it again on every keystroke, and that was most of the
   layout time.  It is now parsed once and handed to ``render()``.  The page
   has no other stylesheet, so nothing about the cascade changes.  Its fonts
   are read while it is parsed, so it is parsed again when one changes.
*  **Screen-sized copies of large pictures.**  WeasyPrint asks its URL
   fetcher for each picture, and for one the slide shows the fetcher answers
   with a copy no larger than the strip can show.  A picture a theme's
   stylesheet names is left alone: its own size can matter to the layout.
   The policy still decides what may be read, and the page, the layout and
   the build are untouched.
*  **Finished frames.**  A slide whose page has not changed, and whose files
   have not changed either, is not drawn again.

None of this touches the build, whose pictures are for ``lighter.py``.  No GTK.

The window keeps its :class:`LiveRenderer` in a worker, through
:class:`LiveProcess`, because one slide is enough to be busy for ever.
"""
from __future__ import annotations

import hashlib
import html as html_module
import io
import logging
import os
import re
from collections import OrderedDict
from urllib.parse import unquote

from . import limits
from .addresses import is_file_address, local_path
from .pagination import measure_folds
from .sources import noting_fetcher
from .theme_loader import file_state
from .thumbnails_render import render_page_png
from .utils import open_picture, upright, upright_size
from .worker import Worker

log = logging.getLogger(__name__)

#: Finished frames kept: enough to walk back and forth through a talk.
FRAMES_KEPT = 48
#: Screen-sized pictures kept.
COPIES_KEPT = 64
#: A picture is only copied when the copy is this much narrower, or more.
WORTH_COPYING = 0.8

_IMG_SRC = re.compile(r'<img src="([^"]*)"')


def _picture_key(address: str, base_url: str) -> str:
    """
    A picture's address in the page, written the same way however it was
    spelt there; "" for one from the web.
    """
    if address.startswith("data:"):
        return address
    # The page writes a path with codes in it, as it has to.
    path = local_path(address if is_file_address(address)
                      else unquote(address), base_url)
    return os.path.normpath(path) if path else ""


class _Lru(OrderedDict):
    """A dictionary that forgets what was used longest ago."""

    def __init__(self, limit: int) -> None:
        super().__init__()
        self.limit = limit

    def recall(self, key):
        value = self.get(key)
        if value is not None:
            self.move_to_end(key)
        return value

    def keep(self, key, value) -> None:
        self[key] = value
        self.move_to_end(key)
        while len(self) > self.limit:
            self.popitem(last=False)


def screen_copy(data: bytes, box: tuple[int, int],
                lossless: bool = False) -> tuple[bytes, str] | None:
    """
    *data* made just large enough to cover *box*, with its MIME type, or None
    when the picture should be used as it is.

    Covering rather than fitting, so a picture cropped to fill a panel still
    has a pixel for every pixel shown.  A camera's rotation is applied here,
    as WeasyPrint would have applied it to the original.  *lossless* makes it
    a PNG whether or not it has anything transparent.
    """
    try:
        image = open_picture(io.BytesIO(data))
        if getattr(image, "is_animated", False):
            return None
        width, height = upright_size(image)
        scale = max(box[0] / width, box[1] / height)
        if scale > WORTH_COPYING:
            return None
        icc = image.info.get("icc_profile")
        image = upright(image)
        if image.mode in ("P", "1"):
            image = image.convert("RGBA")
        image = image.resize(
            (max(1, round(width * scale)), max(1, round(height * scale))),
            reducing_gap=3.0)
        as_png = lossless or image.mode in ("RGBA", "LA", "PA")
        if not as_png and image.mode not in ("RGB", "L", "CMYK"):
            image = image.convert("RGB")
        out = io.BytesIO()
        options = {} if as_png else {"quality": 90}
        if icc:
            options["icc_profile"] = icc
        image.save(out, "PNG" if as_png else "JPEG", **options)
    except Exception:
        # Not a picture Pillow reads (SVG, a font): WeasyPrint's business.
        return None
    return out.getvalue(), "image/png" if as_png else "image/jpeg"


def _unchanged(files: dict) -> bool:
    """Whether every file in *files* is still in the state noted for it."""
    return all(file_state(path) == state for path, state in files.items())


class LiveRenderer:
    """
    Draws one slide's page, remembering what it can for the next one.

    Belongs to one converter and is called from its single frame worker.
    """

    #: It draws where it is called, so it has no process to lend.
    worker: Worker | None = None

    def __init__(self) -> None:
        self.forget()

    def forget(self) -> None:
        """
        Drop everything, as after a theme is edited on disk.

        Called from the main thread, perhaps while the worker is drawing, so
        each store is replaced rather than emptied: a render already under
        way finishes with the ones it started with.
        """
        # (key, CSS, FontConfiguration, the files it read)
        self._sheet: tuple | None = None
        self._frames = _Lru(FRAMES_KEPT)
        self._copies = _Lru(COPIES_KEPT)

    def render(self, html: str, css: str, base_url: str, sources,
               size: tuple[int, int], width_px: int
               ) -> tuple[bytes, int | None]:
        """
        The PNG, *width_px* wide, and the fold line of the one-slide page
        *html*, styled by *css*.  *html* carries no stylesheet of its own.
        """
        key = (hashlib.sha256(html.encode()).digest(),
               hashlib.sha256(css.encode()).digest(), base_url,
               sources.deck_asks, sources.sites, width_px)
        frames = self._frames
        kept = frames.recall(key)
        if kept is not None:
            png, fold, files = kept
            if _unchanged(files):
                return png, fold

        import weasyprint

        sheet, fonts, sheet_files = self._stylesheet(css, base_url, sources)
        files = dict(sheet_files)
        box = (width_px, round(width_px * size[1] / size[0]))
        pictures = {_picture_key(html_module.unescape(src), base_url)
                    for src in _IMG_SRC.findall(html)} - {""}
        fetcher = self._fetcher(sources, box, files, pictures)
        document = weasyprint.HTML(
            string=html, base_url=base_url, url_fetcher=fetcher,
        ).render(stylesheets=[sheet], font_config=fonts)
        fold = measure_folds(document, 1)[0]

        png = render_page_png(document.write_pdf() or b"", 0, width_px)
        if png is None:
            raise RuntimeError(
                "Could not rasterize the slide — Poppler or Cairo is missing."
            )
        # A web picture cannot be asked whether it has changed.
        if not fetcher.went_online:
            frames.keep(key, (png, fold, files))
        return png, fold

    def _stylesheet(self, css: str, base_url: str, sources):
        """
        *css*, parsed under the deck's policy, with its fonts and the state
        of each file it read.
        """
        import weasyprint
        from weasyprint.text.fonts import FontConfiguration

        key = (css, base_url, sources.deck_asks, sources.sites)
        kept = self._sheet
        if kept is None or kept[0] != key or not _unchanged(kept[3]):
            files: dict = {}
            fonts = FontConfiguration()
            sheet = weasyprint.CSS(
                string=css, base_url=base_url,
                url_fetcher=noting_fetcher(sources, files)(),
                font_config=fonts)
            kept = self._sheet = (key, sheet, fonts, files)
        return kept[1:]

    def _fetcher(self, sources, box, files: dict, pictures: set):
        """
        The policy's own fetcher, answering with screen-sized copies of the
        slide's *pictures* and noting in *files* every file the page reads.
        """
        from weasyprint.urls import URLFetcherResponse

        copies = self._copies

        class _ScreenFetcher(noting_fetcher(sources, files)):
            def fetch(self, url, headers=None):
                response = super().fetch(url, headers)
                if _picture_key(url, "") not in pictures:
                    return response

                path = local_path(url)
                if path is not None:
                    copy_key = (path, files[path], box)
                else:
                    copy_key = (hashlib.sha256(url.encode()).digest(), box)
                kept = copies.recall(copy_key)
                if kept is None:
                    data = response.read()
                    response.close()
                    copy = screen_copy(data, box)
                    if copy is None:
                        return URLFetcherResponse(
                            response.url, data, response.headers)
                    copies.keep(copy_key, copy)
                    kept = copy
                else:
                    response.close()
                body, mime = kept
                # Not the file's own address: given a file: response,
                # WeasyPrint reads the file again when it writes the PDF,
                # and would paint the original at the copy's size.
                return URLFetcherResponse(
                    "data:,", body, {"Content-Type": mime})

        return _ScreenFetcher()


# ── In a process of its own ───────────────────────────────────────────────────

#: The worker's own renderer, which it keeps from one call to the next.
_renderer: LiveRenderer | None = None


def _render(*args) -> tuple[bytes, int | None]:
    global _renderer
    if _renderer is None:
        _renderer = LiveRenderer()
    return _renderer.render(*args)


class LiveProcess:
    """
    A :class:`LiveRenderer` in a worker, which is ended if it gets stuck.

    The next picture then starts a new one, and so does the first after
    :meth:`forget`.
    """

    def __init__(self) -> None:
        self._worker = Worker()

    @property
    def worker(self) -> Worker:
        """The process, for what else a picture takes."""
        return self._worker

    def render(self, html: str, css: str, base_url: str, sources,
               size: tuple[int, int], width_px: int
               ) -> tuple[bytes, int | None]:
        return self._worker.call(_render, html, css, base_url, sources, size,
                                 width_px, stall=limits.LIVE_SECONDS,
                                 in_all=limits.LIVE_SECONDS)

    def forget(self) -> None:
        old, self._worker = self._worker, Worker()
        old.stop()

    def close(self) -> None:
        self._worker.stop()
