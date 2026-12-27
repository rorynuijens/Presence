"""
font_popover.py — The list of the system's fonts, with a filter.
"""

from __future__ import annotations

from collections.abc import Callable

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, PangoCairo

from ..handlers import Weakly, connect, connect_call
from ..resources import ui_path


@Gtk.Template(resource_path=ui_path("font-popover"))
class FontPopover(Gtk.Popover):
    """Opens at a widget and hands the chosen family to *on_chosen*."""

    __gtype_name__ = "PresenceFontPopover"

    _search: Gtk.SearchEntry = Gtk.Template.Child("search")
    _list:   Gtk.ListBox     = Gtk.Template.Child("families")

    def __init__(self, anchor: Gtk.Widget,
                 on_chosen: Callable[[str], None]) -> None:
        super().__init__()
        self._on_chosen = on_chosen
        self.set_parent(anchor)
        for family in _system_families():
            self._list.append(_family_row(family))
        self._list.set_filter_func(Weakly(self._matches))
        connect_call(self._search, "search-changed", self._list.invalidate_filter)
        connect(self._list, "row-activated", self._on_activated)
        connect_call(self, "closed", self.unparent)

    def open(self) -> None:
        """Show the list, ready to type a filter."""
        self.popup()
        self._search.grab_focus()

    def _matches(self, row: Gtk.ListBoxRow, *_args) -> bool:
        return self._search.get_text().lower() in row.family.lower()

    def _on_activated(self, _list, row: Gtk.ListBoxRow) -> None:
        self._on_chosen(row.family)
        self.popdown()


def _system_families() -> list[str]:
    fonts = PangoCairo.FontMap.get_default().list_families()
    return sorted({f.get_name() for f in fonts}, key=str.lower)


def _family_row(family: str) -> Gtk.ListBoxRow:
    label = Gtk.Label(label=family, xalign=0.0, margin_start=8, margin_end=8,
                      margin_top=4, margin_bottom=4)
    row = Gtk.ListBoxRow(child=label)
    row.family = family
    return row
