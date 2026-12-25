"""
save_as.py — Saving a document somewhere else.

The chooser, the checks on what it gives back, and the move.  The document
stays where it was until everything is in the new place.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, Gtk

from . import pres_folder
from .app_utils import make_file_filter, make_filter_store
from .document_questions import ask_replace_file
from .i18n import _
from .slides import bundle
from .slides.files import TextFormat, write_file

if TYPE_CHECKING:
    from .disk_watch import Stamp
    from .document_controller import DocumentController, DocumentHost

Done = Callable[[], None] | None


class SaveAs:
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

    # ── Moving there ──────────────────────────────────────────────────────────

    def to_markdown(self, path: Path, on_done: Done = None) -> None:
        """
        Save as a plain .md at *path*, and bring the deck's files along.

        A deck finds its pictures from its own folder, so what it points at
        is copied next to the new .md.  From a bundle that is all of assets/:
        the folder it is unpacked in goes away once the bundle is let go.
        """
        docs = self._documents
        problems: list[str] = []
        if docs.file_path is None:
            problems = pres_folder.copy_guide_pictures(
                self._win.editor.get_text(), path.parent)
        elif docs.file_path.parent != path.parent:
            problems = pres_folder.copy_out(
                self._win.editor.get_text(), docs.file_path.parent,
                path.parent, whole_assets=docs.pres_path is not None)
        self._move(path, None, None, problems, on_done)

    def to_bundle(self, pres_path: Path, on_done: Done = None) -> None:
        """
        Save as a .pres bundle at *pres_path*.

        Makes a new working folder and fills it with what the deck uses:
        everything from the old bundle, or, from a loose .md, assets/ and
        each file the deck points at.
        """
        docs = self._documents
        folder = docs.make_pres_folder()
        if folder is None:
            return
        problems = pres_folder.fill(folder, self._win.editor.get_text(),
                                    docs.file_path, docs.pres_temp_dir)
        self._move(folder / bundle.SLIDES_NAME, pres_path, folder,
                   problems, on_done)

    def _move(self, path: Path, pres_path: Path | None, folder: Path | None,
              problems: list[str], on_done: Done) -> None:
        """
        Write the document at *path*, and in *pres_path*, then move there.

        *problems* are the files that did not come along; the writer is told
        once the document is saved.
        """
        docs = self._documents
        text = self._win.editor.get_text()
        stored = docs.stored.fitting(text)
        docs.saving = text

        def written(error: Exception | None, stamp: Stamp | None = None) -> None:
            if error is not None:
                pres_folder.remove(folder)
                docs.saved(text, error)
                return
            self._arrive(text, stored, (path, pres_path, folder), stamp,
                         problems, on_done)

        # The chooser has asked about replacing the file, so this does not.
        try:
            write_file(path, stored.encode(text))
        except OSError as e:
            written(e)
            return
        if pres_path is None:
            written(None)
        else:
            docs.packer.pack(pres_path, path, written, theme_text=text)

    def _arrive(self, text: str, stored: TextFormat,
                place: tuple[Path, Path | None, Path | None],
                stamp: Stamp | None, problems: list[str],
                on_done: Done) -> None:
        """*text* is in its new *place*, so that is where the document is."""
        docs, win = self._documents, self._win
        _path, _pres_path, folder = place
        was_draft, old_folder = docs.file_path is None, docs.pres_temp_dir
        if folder and win.editor.get_text() != text:
            # Typed on while it was packed; a new picture has to come too.
            problems = problems + pres_folder.fill(
                folder, win.editor.get_text(), docs.file_path, old_folder)
        docs.recovery.forget()          # the words are safe under a new name
        docs.move_to(*place, stored)
        if old_folder != folder:
            docs.packer.finish()        # a build may still be packing it
            pres_folder.remove(old_folder)
        if problems:
            # A toast that stays: the next build would clear the banner.
            win.show_toast(
                _("Saved, but not every file came along: {problems}").format(
                    problems="; ".join(problems)), timeout=0)
        if was_draft and self._adopt_draft_pictures():
            # The pictures have new addresses, so it is written once more.
            docs.modified, docs.saving = True, None
            docs.write_document(on_done=lambda: docs.after_save(on_done),
                                overwrite=True)
            return
        docs.saved(text, None, stamp, lambda: docs.after_save(on_done))

    def _adopt_draft_pictures(self) -> bool:
        """
        Bring a first-time-saved draft's pictures into its new folder.

        A saved deck may only read its own folder, so pictures a draft
        pointed at elsewhere on disk are copied into assets/.  Returns
        whether that changed the text.
        """
        win = self._win
        if not win.editor.adopt_outside_pictures():
            return False
        win.clock.document_replaced(win.editor.get_text())
        return True
