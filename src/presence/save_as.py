"""
save_as.py — Asking where to save a document.

The chooser, and the checks on what it gives back.  Saving there is
:mod:`document_controller`'s.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, Gtk

from .app_utils import make_file_filter, make_filter_store
from .document_questions import ask_replace_file
from .i18n import _

if TYPE_CHECKING:
    from .document_controller import DocumentController, DocumentHost

Done = Callable[[], None] | None


class SaveAsChooser:
    """Asks where one window's document should go, and sends it there."""

    def __init__(self, window: DocumentHost,
                 documents: DocumentController) -> None:
        self._win = window
        self._documents = documents

    def ask(self, on_done: Done = None) -> None:
        """Show the chooser.  *on_done* runs once the document is on disk."""
        dialog = Gtk.FileDialog()
        dialog.set_title(_("Save as"))
        dialog.set_filters(make_filter_store(
            make_file_filter(_("Presence bundle"), "*.pres"),
            make_file_filter(_("Markdown files"), "*.md"),
        ))
        if self._documents.pres_path:
            dialog.set_initial_file(
                Gio.File.new_for_path(str(self._documents.pres_path)))
        self._win.hold_file_dialog(dialog)
        dialog.save(self._win, None,
                    lambda d, result: self._on_response(d, result, on_done))

    def _on_response(self, dialog, result, on_done: Done) -> None:
        self._win.hold_file_dialog(None)
        try:
            path_str = dialog.save_finish(result).get_path()
        except GLib.Error:
            return                      # cancelled — nothing was written
        if path_str:
            self.save_to(Path(path_str), on_done)

    def save_to(self, path: Path, on_done: Done = None) -> None:
        """
        Save the document at *path*, a bundle unless its name says otherwise.

        The chooser has already asked about replacing the file it was given.
        It knows nothing of a name completed here, so that one is asked about.
        """
        save = lambda: self._save(path, on_done)      # noqa: E731
        if not path.suffix:
            path = path.with_suffix(".pres")
            if path.exists():
                ask_replace_file(self._win, path.name, save)
                return
        save()

    def _save(self, path: Path, on_done: Done) -> None:
        if not os.access(path.parent, os.W_OK):
            self._win.show_error(
                _("Cannot write to '{parent}' — permission denied.").format(
                    parent=path.parent))
        elif path.suffix.lower() == ".pres":
            self._documents.setup_pres_save(path, on_done=on_done)
        else:
            self._documents.save_as_markdown(path, on_done=on_done)
