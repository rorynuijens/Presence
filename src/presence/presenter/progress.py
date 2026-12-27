"""
progress.py — One dot per slide, filled to where the talk is.
"""

from __future__ import annotations

import math

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from ..handlers import Weakly


class ProgressDots(Gtk.DrawingArea):
    """The strip of dots under the presenter's header."""

    __gtype_name__ = "PresenceProgressDots"

    #: The most dots drawn.  Past this each stands for more than one slide,
    #: so the row always fits.
    MAX_DOTS = 60

    def __init__(self) -> None:
        super().__init__()
        self._current  = 0
        self._n_slides = 0
        self.set_draw_func(Weakly(self._draw))

    def show_slide(self, current: int, n_slides: int) -> None:
        """Fill the dots up to slide *current* of *n_slides*."""
        self._current, self._n_slides = current, n_slides
        # Not before the widget has been given a size to draw at.
        if self.get_realized():
            self.queue_draw()

    def _draw(self, _area: Gtk.DrawingArea, cr, width: int, height: int) -> None:
        """
        Cairo draw function for the slide progress bar.

        Renders one dot per slide in a single horizontal row.  The current
        slide and all previous slides are filled with the accent colour;
        future slides are drawn as outlines.  When the deck has more slides
        than MAX_DOTS the dots compress to fit, otherwise each dot
        is 8 px wide.

        The dots are spread across the whole strip rather than packed at a
        fixed pitch, so how far along the row a dot sits is how far into the
        deck it is — which is the thing being read from the back of a room.

        Designed to be readable at a glance from 2–3 metres:
          ●   ●   ●   ○   ○   ○   ← clear at-a-glance progress
        """
        n = self._n_slides
        if n < 2:
            return   # single-slide deck — no progress bar needed

        # ── Geometry ──────────────────────────────────────────────────────────
        n_dots   = min(n, self.MAX_DOTS)
        # Dot diameter: 8 px normally, compressed if many slides
        dot_d    = min(8, max(4, (width - 8) // (n_dots * 2)))
        cy       = height / 2
        r        = dot_d / 2
        # First and last dot sit against the ends, so the row measures the
        # whole strip.  A one-dot row would divide by zero, hence the guard.
        step     = (width - dot_d) / (n_dots - 1) if n_dots > 1 else 0.0

        # ── Colours from GTK style context ────────────────────────────────────
        # Use the Adwaita accent colour so the bar inherits any user accent.
        style = self.get_style_context()
        # Filled dots: accent colour (bright, prominent)
        fg_rgba = style.lookup_color("accent_bg_color")
        if fg_rgba[0]:   # (found, Gdk.RGBA)
            fc = fg_rgba[1]
            fill_r, fill_g, fill_b, fill_a = fc.red, fc.green, fc.blue, 1.0
        else:
            fill_r, fill_g, fill_b, fill_a = 0.85, 0.85, 0.85, 1.0

        # Empty dots: dim colour
        dim_rgba = style.lookup_color("window_fg_color")
        if dim_rgba[0]:
            dc = dim_rgba[1]
            dim_r, dim_g, dim_b = dc.red, dc.green, dc.blue
        else:
            dim_r, dim_g, dim_b = 0.5, 0.5, 0.5

        # When n > MAX_DOTS each dot represents multiple slides.
        # The "filled" boundary is at the proportional position.
        filled_dots = round((self._current + 1) / n * n_dots)

        for i in range(n_dots):
            cx = r + i * step
            cr.arc(cx, cy, r, 0, 2 * math.pi)
            if i < filled_dots:
                cr.set_source_rgba(fill_r, fill_g, fill_b, fill_a)
                cr.fill()
            else:
                cr.set_source_rgba(dim_r, dim_g, dim_b, 0.4)
                cr.arc(cx, cy, r - 0.5, 0, 2 * math.pi)
                cr.set_line_width(1.0)
                cr.stroke()
