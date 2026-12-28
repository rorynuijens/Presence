"""
save_as.py — Saving a document somewhere else.

The chooser, the checks on what it gives back, and the move.  The document
stays where it was until everything is in the new place.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from . import pres_folder
from .app_utils import make_file_filter
from .file_dialogs import ask_where_to_save, check_destination
from .i18n import _
from .model import parse_deck
from .slides import bundle
from .slides.files import TextFormat, write_file
from .slides.splitter import infer_slide_title

if TYPE_CHECKING:
    from .disk_watch import Stamp
    from .document_controller import DocumentController, DocumentHost

Done = Callable[[], None] | None

#: The endings a document can be saved with.  A name without one is a bundle.
_ENDINGS = (".pres", ".md", ".markdown", ".txt")
#: The longest name made from a title: a file name holds 255 bytes.
_LONGEST_NAME = 60


def name_from(text: str) -> str:
    """
    A file name, without its ending, for the unsaved deck in *text*.

    It is the title in the settings, or else on the first slide.  Empty when
    there is neither.
    """
    deck = parse_deck(text)
    title = str(deck.meta.get("title") or "").strip()
    if not title and deck.slides:
        title = infer_slide_title(deck.slides[0].body, fallback="")
    title = re.sub(r"[/\\]", "-", title)
    title = " ".join("".join(c if c.isprintable() else " " for c in title).split())
    # A name that starts with a dot is a hidden file.
    return title.lstrip(". ")[:_LONGEST_NAME].rstrip()


def _real(path: Path) -> Path:
    """*path* without links, as open_file() has it: one file has one address."""
    return Path(os.path.realpath(path))


class SaveAs:
    """Asks where one window's document should go, and sends it there."""

    def __init__(self, window: DocumentHost,
                 documents: DocumentController) -> None:
        self._win = window
        self._documents = documents

    def ask(self, on_done: Done = None) -> None:
        """Show the chooser.  *on_done* runs once the document is on disk."""
        suggested = self._suggested()
        filters = [make_file_filter(_("Presence bundle"), "*.pres"),
                   make_file_filter(_("Markdown files"), "*.md")]
        if suggested.suffix.lower() != ".pres":
            filters.reverse()           # the first one is on
        ask_where_to_save(
            self._win, _("Save as"), filters, suggested=suggested, endings=self._endings(),
            on_chosen=lambda path: self._save(path, on_done),
            on_error=self._win.show_error)

    def _suggested(self) -> Path:
        """Where the document is, or a name for one that is nowhere yet."""
        name = name_from(self._win.editor.get_text()) or self._documents.display_name
        return self._documents.display_path or Path(f"{name}.pres")

    def _endings(self) -> tuple[str, ...]:
        """The endings a name can have: the document may keep its own."""
        path = self._documents.display_path
        own = path.suffix.lower() if path else ""
        return (*_ENDINGS, own) if own else _ENDINGS

    def save_to(self, path: Path, on_done: Done = None) -> None:
        """Save the document at *path*, a bundle unless its name says otherwise."""
        check_destination(self._win, path, self._endings(),
                          on_chosen=lambda path: self._save(path, on_done),
                          on_error=self._win.show_error)

    def _save(self, path: Path, on_done: Done) -> None:
        if path.suffix.lower() == ".pres":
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
        docs, path = self._documents, _real(path)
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
        docs, pres_path = self._documents, _real(pres_path)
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
