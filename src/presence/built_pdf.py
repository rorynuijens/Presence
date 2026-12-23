"""
built_pdf.py — What the menu offers to do with the PDF a build wrote.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Protocol

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk

from .i18n import _

if TYPE_CHECKING:                       # imported for the annotations only
    from .build_coordinator import BuildCoordinator
    from .document_controller import DocumentController

log = logging.getLogger(__name__)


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
        """
        Open the built PDF in the writer's PDF viewer.

        Gtk.FileLauncher asks the desktop to open the file.  Inside Flatpak
        it goes through the OpenURI portal, which hands the viewer the file
        itself, so a PDF in the sandbox's private /tmp opens too.  If no
        viewer answers, the folder holding the PDF is opened instead.

        Nothing here runs a program outside the sandbox, so the app needs no
        permission to do that (test_sandbox_escape.py checks it stays so).
        """
        pdf_path = self._win.documents.output_path
        if not (pdf_path and pdf_path.exists()):
            return
        launcher = Gtk.FileLauncher.new(Gio.File.new_for_path(str(pdf_path)))
        launcher.launch(self._win, None, self._on_launch_finish)

    def _on_launch_finish(self, launcher, result) -> None:
        try:
            launcher.launch_finish(result)
        except GLib.Error as e:
            log.warning("PDF launch via portal failed (%s): %s", e.domain, e.message)
            launcher.open_containing_folder(self._win, None, self._on_folder_finish)

    def _on_folder_finish(self, launcher, result) -> None:
        try:
            launcher.open_containing_folder_finish(result)
        except GLib.Error as e:
            self._win.show_error(_("Could not open the PDF: {error}. It is at "
                                   "{path}").format(error=e.message,
                                                    path=self._win.documents.output_path))

    def copy_path(self, *_args) -> None:
        """Copy the output PDF path to the clipboard."""
        if self._win.documents.output_path:
            display = Gdk.Display.get_default()
            if display:
                display.get_clipboard().set(str(self._win.documents.output_path))
            self._win.show_toast(_("PDF path copied to clipboard"), timeout=2)

    def show_folder(self, *_args) -> None:
        """Open the output folder in the system file manager."""
        if self._win.documents.pres_path:
            folder = Gio.File.new_for_path(str(self._win.documents.pres_path.parent))
        elif self._win.documents.output_path and self._win.documents.output_path.parent.exists():
            folder = Gio.File.new_for_path(str(self._win.documents.output_path.parent))
        elif self._win.documents.file_path:
            folder = Gio.File.new_for_path(str(self._win.documents.file_path.parent))
        else:
            # Transient: user triggered this without a file loaded.
            self._win.show_toast(_("No output folder to open."))
            return
        launcher = Gtk.FileLauncher.new(folder)
        launcher.launch(self._win, None, None)
