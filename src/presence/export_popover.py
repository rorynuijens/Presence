"""
export_popover.py — The Export button's list of formats, and nothing else.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

from .handlers import Weakly, connect
from .resources import ui_path

if TYPE_CHECKING:                       # imported for the annotation only
    from .export_controller import ExportController


@Gtk.Template(resource_path=ui_path("export-popover"))
class ExportPopover(Gtk.Popover):
    """One row per format.  Choosing one closes the popover and exports."""

    __gtype_name__ = "PresenceExportPopover"

    _pdf_row:     Adw.ActionRow = Gtk.Template.Child("pdf_row")
    _html_row:    Adw.ActionRow = Gtk.Template.Child("html_row")
    _images_row:  Adw.ActionRow = Gtk.Template.Child("images_row")
    _handout_row: Adw.ActionRow = Gtk.Template.Child("handout_row")
    _script_row:  Adw.ActionRow = Gtk.Template.Child("script_row")

    def start(self, exports: ExportController) -> None:
        """Bind each row to its export in *exports*."""
        for row, export in (
            (self._pdf_row,     exports.export_pdf),
            (self._html_row,    exports.export_html),
            (self._images_row,  exports.export_images),
            (self._handout_row, exports.export_handout),
            (self._script_row,  exports.export_script),
        ):
            connect(row, "activated", self._on_activated, Weakly(export))

    def _on_activated(self, _row, export) -> None:
        self.popdown()
        export()
