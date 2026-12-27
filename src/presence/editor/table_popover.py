"""
table_popover.py — A grid to pick a table's size from.
"""

from __future__ import annotations

from collections.abc import Callable

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from ..handlers import Weakly, connect, connect_call
from ..i18n import _
from ..resources import ui_path


@Gtk.Template(resource_path=ui_path("table-popover"))
class TablePopover(Gtk.Popover):
    """Hover over the grid to choose the size, and click to insert."""

    __gtype_name__ = "PresenceTablePopover"

    _MAX_COLS = 6
    _MAX_ROWS = 6
    _CELL_PX  = 22
    _GAP_PX   = 3

    _size_label: Gtk.Label       = Gtk.Template.Child("size_label")
    _grid:       Gtk.DrawingArea = Gtk.Template.Child("grid")

    def __init__(self, anchor: Gtk.Widget,
                 insert: Callable[[int, int], None]) -> None:
        super().__init__()
        self._insert = insert
        self._hover_col = 0
        self._hover_row = 0
        self.set_parent(anchor)

        pitch = self._CELL_PX + self._GAP_PX
        self._grid.set_size_request(self._MAX_COLS * pitch + self._GAP_PX,
                                    self._MAX_ROWS * pitch + self._GAP_PX)
        self._grid.set_draw_func(Weakly(self._draw))

        motion = Gtk.EventControllerMotion()
        connect(motion, "motion", self._on_motion)
        connect_call(motion, "leave", self._hover, 0, 0)
        self._grid.add_controller(motion)

        click = Gtk.GestureClick()
        connect(click, "released", self._on_click)
        self._grid.add_controller(click)

    def _draw(self, area, cr, _width: int, _height: int) -> None:
        gap = self._GAP_PX
        sz  = self._CELL_PX
        style = area.get_style_context()
        found, accent = style.lookup_color("accent_bg_color")
        if not found:
            accent = style.get_color()
        # The unlit cells and their edges are the popover's own foreground at
        # low alpha, not a fixed grey: a grid drawn in one shade would be a
        # dark block on a light popover or an invisible one on a dark popover.
        fg = style.get_color()
        for row in range(self._MAX_ROWS):
            for col in range(self._MAX_COLS):
                x = col * (sz + gap) + gap
                y = row * (sz + gap) + gap
                selected = (col < self._hover_col
                            and row < self._hover_row)
                if selected:
                    cr.set_source_rgba(accent.red, accent.green, accent.blue, 0.85)
                else:
                    cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.18)
                cr.rectangle(x, y, sz, sz)
                cr.fill()
                cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.35)
                cr.rectangle(x, y, sz, sz)
                cr.stroke()

    def _on_motion(self, _ctrl, x: float, y: float) -> None:
        pitch = self._CELL_PX + self._GAP_PX
        self._hover(min(self._MAX_COLS, int(x // pitch) + 1),
                    min(self._MAX_ROWS, int(y // pitch) + 1))

    def _hover(self, col: int, row: int) -> None:
        """Light *col* by *row* cells, and say so above them."""
        if (col, row) == (self._hover_col, self._hover_row):
            return
        self._hover_col, self._hover_row = col, row
        self._size_label.set_label(
            _("{col} × {row} table").format(col=col, row=row)
            if col > 0 and row > 0 else _("Insert table"))
        self._grid.queue_draw()

    def _on_click(self, *_args) -> None:
        cols, rows = self._hover_col, self._hover_row
        if cols < 1 or rows < 1:
            return
        self.popdown()
        self._insert(cols, rows)
