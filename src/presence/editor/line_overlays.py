"""
line_overlays.py — What is drawn over the text, line by line.

The slide bands name each slide at its boundary, and the fold rules show
where a slide runs out of room.  Both are drawn on top of the text view and
follow it as it scrolls.
"""

from __future__ import annotations

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Pango

try:
    from gi.repository import PangoCairo
except ImportError:                     # the rules are then drawn unnamed
    PangoCairo = None

from ..handlers import Weakly
from ..i18n import _
from .markup_tags import SEP_SPACE, STEP_SPACE
from .slide_blocks import SlideBlocks


class _LineOverlay(Gtk.DrawingArea):
    """Something drawn at certain lines of a text view."""

    def __init__(self) -> None:
        super().__init__()
        self._view: Gtk.TextView | None = None
        self._blocks: SlideBlocks | None = None
        self.set_draw_func(Weakly(self._draw_over_text))

    def attach(self, view: Gtk.TextView, blocks: SlideBlocks) -> None:
        """Draw over *view*, at the lines *blocks* knows."""
        self._view, self._blocks = view, blocks

    def _draw_over_text(self, _area, cr, width: int, height: int) -> None:
        if self._view is not None and self._view.get_realized():
            self._draw(cr, width, height)

    def _draw(self, cr, width: int, height: int) -> None:
        raise NotImplementedError

    def _line_y(self, line_no: int, height: int, margin: int) -> float | None:
        """
        Where *line_no* is in this overlay, or None when it is out of sight.

        buffer_to_window_coords(TEXT) already accounts for the view's top
        margin, and the view sits at the overlay's origin, so the value needs
        no further adjustment.
        """
        ok, it = self._view.get_buffer().get_iter_at_line(line_no)
        if not ok:
            return None
        _x, y = self._view.buffer_to_window_coords(
            Gtk.TextWindowType.TEXT, 0, self._view.get_iter_location(it).y)
        return float(y) if -margin <= y <= height + margin else None

    def _label(self) -> Pango.Layout | None:
        """
        A layout for the small names in the margin.

        The widget makes it, so that it grows with the desktop's text size.
        """
        if PangoCairo is None:
            return None
        layout = self.create_pango_layout(None)
        layout.set_font_description(Pango.FontDescription.from_string("Sans 8"))
        return layout

    @staticmethod
    def _rule(cr, y: float, end: float, rgba: tuple, dashed: bool = False) -> None:
        cr.save()
        cr.set_source_rgba(*rgba)
        cr.set_line_width(1.0)
        if dashed:
            cr.set_dash([3.0, 3.0])
        cr.move_to(0.0, y)
        cr.line_to(max(0.0, end), y)
        cr.stroke()
        cr.restore()

    def _named_rule(self, cr, layout: Pango.Layout | None, name: str,
                    y: float, width: int, colour: tuple,
                    alphas: tuple[float, float], dashed: bool = False) -> None:
        """A rule that stops short of *name*, written at the right."""
        name_w = name_h = 0.0
        if layout is not None:
            layout.set_text(name, -1)
            name_w, name_h = layout.get_pixel_size()
        self._rule(cr, y, width - name_w - 20.0, (*colour, alphas[0]), dashed)
        if layout is not None:
            cr.save()
            cr.set_source_rgba(*colour, alphas[1])
            cr.move_to(width - name_w - 12.0, y - name_h / 2)
            PangoCairo.show_layout(cr, layout)
            cr.restore()


class SlideBands(_LineOverlay):
    """
    A rule at each slide boundary, naming the slide it opens.

    The separators are the document's real structure, and as bare "---" in a
    monospace stream they would be its faintest signal.  Drawn this way the
    source scrolls like a deck.
    """

    __gtype_name__ = "PresenceSlideBands"

    _GREY = (0.55, 0.55, 0.55)

    def _draw(self, cr, width: int, height: int) -> None:
        layout = self._label()
        focus = self._blocks.focus_range
        for number, line, title in self._blocks.sep_bands:
            y = self._line_y(line, height, 40)
            if y is None:
                continue
            # In focus mode a full-strength rule across a dimmed page would
            # be the loudest thing left on it.  Only the two that bracket the
            # slide you are in stay lit; the rest recede with their text.
            lit = focus is None or line in (focus[0] - 1, focus[1] + 1)
            fade = 1.0 if lit else 0.3
            # Float the rule in the space the separator tag opens above the
            # line, so it never strikes through the "---" glyphs.
            self._named_rule(cr, layout, f"{number} \u00b7 {title}",
                             round(y - SEP_SPACE / 2) + 0.5, width, self._GREY,
                             (0.45 * fade, 0.95 * fade))

        # A step marker is a boundary inside a slide, so it gets a rule of
        # the same hand and less of it: dashed, half width, no name — there
        # is nothing to name, since what follows is the same slide.
        for line in self._blocks.step_bands:
            y = self._line_y(line, height, 40)
            if y is None:
                continue
            lit = focus is None or focus[0] <= line <= focus[1]
            self._rule(cr, round(y - STEP_SPACE / 2) + 0.5, width * 0.5,
                       (*self._GREY, 0.35 * (1.0 if lit else 0.3)), dashed=True)


class FoldRules(_LineOverlay):
    """
    A hairline where each slide stops fitting, labelled in the margin.

    Markdown is unbounded and a slide is 1280x720; this is the only place
    that tension is visible while writing.
    """

    __gtype_name__ = "PresenceFoldRules"

    _RED = (0.85, 0.30, 0.25)

    def __init__(self) -> None:
        super().__init__()
        # Marks rather than line numbers, so the rules stay with the content
        # they describe while the writer edits above them.
        self._marks: list[Gtk.TextMark] = []

    def set_lines(self, lines: list[int | None] | None) -> None:
        """
        Mark the lines where each slide runs out of room.

        *lines* holds one entry per slide: a 0-based line number, or None
        for a slide that fits.
        """
        buffer = self._view.get_buffer()
        for mark in self._marks:
            buffer.delete_mark(mark)
        self._marks = []
        for line_no in lines or ():
            if line_no is None or not 0 <= line_no < buffer.get_line_count():
                continue
            ok, it = buffer.get_iter_at_line(line_no)
            if ok:
                self._marks.append(buffer.create_mark(None, it, True))
        self.queue_draw()

    def _draw(self, cr, width: int, height: int) -> None:
        if not self._marks:
            return
        layout = self._label()
        focus = self._blocks.focus_range
        for mark in self._marks:
            line = self._view.get_buffer().get_iter_at_mark(mark).get_line()
            y = self._line_y(line, height, 20)
            if y is None:
                continue
            # A red warning about a slide you are not writing is exactly the
            # interruption focus mode exists to remove.
            lit = focus is None or focus[0] <= line <= focus[1]
            fade = 1.0 if lit else 0.25
            self._named_rule(cr, layout, _("slide is full"), round(y) + 0.5,
                             width, self._RED, (0.75 * fade, 0.9 * fade),
                             dashed=True)
