"""
built_pdf.py — What the menu offers to do with the PDF a build wrote.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gio, Gtk

from .app_utils import open_on_desktop
from .i18n import _

if TYPE_CHECKING:                       # imported for the annotations only
    from .build_coordinator import BuildCoordinator
    from .document_controller import DocumentController


class PdfHost(Protocol):
    """
    What this class needs from the window it belongs to.

    Also a Gtk.Window: the desktop's file launcher is parented on it.
    """

    builds:    BuildCoordinator
    documents: DocumentController

    def show_error(self, message: str) -> None: ...
    def show_toast(self, message: str, timeout: int = ...,
                   button: str | None = ..., on_button=...) -> None: ...


class BuiltPdf:
    """Opens the built PDF, shows its folder and copies its path."""

    def __init__(self, window: PdfHost) -> None:
        self._win = window

    def open(self, *_args) -> None:
        self._win.builds.with_current_build(self._open_built)

    def _open_built(self) -> None:
        """Open the built PDF in the writer's PDF viewer."""
        pdf_path = self._win.builds.built_pdf
        if pdf_path is not None:
            open_on_desktop(self._win, pdf_path, self._win.show_error)

    def copy_path(self, *_args) -> None:
        """Copy the built PDF's path to the clipboard."""
        pdf_path = self._win.builds.built_pdf
        if pdf_path is None:
            self._win.builds.with_current_build(self.copy_path)
        else:
            display = Gdk.Display.get_default()
            if display:
                display.get_clipboard().set(str(pdf_path))
            self._win.show_toast(_("PDF path copied to clipboard"), timeout=2)

    def show_folder(self, *_args) -> None:
        """Open the output folder in the system file manager."""
        docs, built = self._win.documents, self._win.builds.built_pdf
        if docs.pres_path:
            shown = docs.pres_path
        elif built is not None and built.parent.exists():
            shown = built
        elif docs.file_path:
            shown = docs.file_path
        else:
            # Transient: user triggered this without a file loaded.
            self._win.show_toast(_("No output folder to open."))
            return
        launcher = Gtk.FileLauncher.new(Gio.File.new_for_path(str(shown.parent)))
        launcher.launch(self._win, None, None)
