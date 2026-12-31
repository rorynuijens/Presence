"""
drawn_pages.py — Pages of the built PDF, drawn before they are wanted.

Both windows of a talk have one: the audience screen at the size of the
room's screen, and the presenter for its small pictures of reveal steps.
Drawing a page takes long enough to feel in the key that asks for it.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Sequence

import gi
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, GLib

from ..slides.thumbnails_render import PdfPages


def texture_of(surface) -> Gdk.Texture:
    """A drawn page as it goes on screen: cairo's own pixels, with no PNG between."""
    surface.flush()
    return Gdk.MemoryTexture.new(
        surface.get_width(), surface.get_height(), Gdk.MemoryFormat.B8G8R8A8_PREMULTIPLIED,
        GLib.Bytes.new(bytes(surface.get_data())), surface.get_stride())


class DrawnPages:
    """
    The pages around the stop on screen, and no others.

    *pages* has the PDF page of every stop, or None for a stop that is not to
    be drawn.  *around* says which stops to have ready, counted from the one
    on screen and in the order to draw them.  *after_drawing* is called on
    the thread, after each page.
    """

    def __init__(self, pages: Sequence[int | None], width: int,
                 around: tuple[int, ...] = (0, 1),
                 after_drawing: Callable[[], None] | None = None) -> None:
        self._page_of = list(pages)
        self._around = around
        self._after_drawing = after_drawing
        #: How wide a page is drawn, in pixels.
        self.width = width
        #: The parsed deck; nothing is drawn without one.
        self.pdf: PdfPages | None = None
        #: What is ready, per stop; None for one that could not be drawn.
        self.kept: dict[int, Gdk.Texture | None] = {}
        #: Whether a thread is drawing one.
        self.drawing = False
        self._stop = 0
        self._closed = False

    def page_of(self, stop: int) -> int | None:
        """The PDF page *stop* is on, or None when it has none."""
        return self._page_of[stop] if 0 <= stop < len(self._page_of) else None

    def picture(self, stop: int) -> Gdk.Texture | None:
        """
        Stop *stop*, drawn on the spot if it is not ready.

        That is only so after a jump, or when the speaker is quicker than
        the thread.
        """
        page = self.page_of(stop)
        if self.kept.get(stop) is None and page is not None and self.pdf is not None:
            self.kept[stop] = self.pdf.render(page, self.width, texture_of)
        return self.kept.get(stop)

    def move_to(self, stop: int) -> None:
        """The talk is at *stop*: draw what comes next, and let go of the rest."""
        self._stop = stop
        self._draw_ahead()

    def redraw(self, width: int) -> None:
        """Draw at *width* from now on; what was drawn at another one goes."""
        self.width = width
        self.kept = {}

    def _draw_ahead(self) -> None:
        wanted = [self._stop + offset for offset in self._around]
        self.kept = {stop: page for stop, page in self.kept.items()
                     if stop in wanted}
        if self.drawing or self._closed or self.pdf is None:
            return
        for stop in wanted:
            page = self.page_of(stop)
            if page is not None and stop not in self.kept:
                self.drawing = True
                threading.Thread(target=self._draw, daemon=True,
                                 args=(self.pdf, stop, page, self.width)).start()
                return

    def _draw(self, pdf: PdfPages, stop: int, page: int, width: int) -> None:
        drawn = pdf.render(page, width, texture_of)
        if self._after_drawing is not None:
            self._after_drawing()
        GLib.idle_add(self.store, stop, drawn, width)

    def store(self, stop: int, drawn: Gdk.Texture | None,
              width: int | None = None) -> bool:
        """
        Keep the page the thread drew, unless the talk has moved on.

        One drawn at a *width* no longer wanted is drawn again.
        """
        self.drawing = False
        if not self._closed:
            if width in (None, self.width):
                self.kept.setdefault(stop, drawn)
            self._draw_ahead()
        return GLib.SOURCE_REMOVE

    def close(self) -> None:
        """Let every page go.  A page still being drawn is not kept."""
        self._closed = True
        self.kept = {}
        self.pdf = None
