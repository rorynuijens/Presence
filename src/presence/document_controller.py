"""
document_controller.py — The document as a file on disk.

Opening, saving, saving-as, autosaving, the unsaved-changes question and the
`.pres` bundle, in one place.  All of it is about the Markdown; none of it is
about the build, which is :mod:`build_coordinator`'s subject.

Three things are worth keeping in view while reading this:

*  **This owns where the document is.**  ``file_path``, ``output_path``,
   ``pres_path``, ``pres_temp_dir`` and ``modified`` live here, not on the
   window, so exactly one class can move the document.  The window asks
   (``self.documents.file_path``); nothing writes these but this class.
*  **Save never builds.**  Writing the file and producing a PDF are separate
   verbs; a build takes seconds, and Ctrl+S must not.  ``save()`` converts
   afterwards only when the writer has asked for that in Settings.
*  **A .pres bundle is a directory pretending to be a file.**  ``file_path``
   is always the Markdown inside it, ``pres_path`` the bundle the writer
   thinks they are editing; the title, the recent list and the recovery key
   all follow ``pres_path`` when there is one — which is what
   ``display_path`` answers.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk

from . import pres_folder
from .bundle_packer import BundlePacker, Packed
from .carried_theme import offer_carried_theme
from .disk_watch import DiskWatch, Stamp
from .document_questions import (ask_open_anyway, ask_overwrite,
                                 ask_save_changes)
from .draft_recovery import DraftRecovery
from .i18n import _
from .save_as import SaveAs
from .session import save_recent_file
from .slides import bundle
from .slides.diagnostics import encoding_warning
from .slides.files import NotTextError, TextFormat, read_text, write_file
from .web_pictures import WebPictures

if TYPE_CHECKING:                       # imported for the annotations only
    from .build_coordinator import BuildCoordinator
    from .converter import Converter
    from .editor import Editor
    from .open_controller import OpenController
    from .panel_controller import PanelController
    from .prefs import PresentationPrefs
    from .settle_clock import SettleClock

log = logging.getLogger(__name__)

# The name a document has before it has been saved anywhere.
UNTITLED = _("Untitled")


class DocumentHost(Protocol):
    """
    What this class needs from the window it belongs to.

    Written down so it can be checked, and so it cannot quietly grow — see
    :class:`build_coordinator.BuildHost`.  Also a Gtk.Window: the Save As
    chooser and the unsaved-changes question are both parented on it.
    """

    editor:         Editor
    builds:         BuildCoordinator
    # Its own, read off the *other* windows when checking for a second copy
    # of a file that is already open.
    documents:      DocumentController
    clock:          SettleClock
    converter:      Converter
    prefs:          PresentationPrefs
    # A theme installed from a bundle has to appear in its theme list.
    panels:         PanelController
    # And a file that was opened or saved, in the recent files.
    opening:        OpenController

    def show_toast(self, message: str, timeout: int = ...,
                   button: str | None = ..., on_button=...) -> None: ...
    def show_error(self, message: str) -> None: ...
    def set_document_title(self, name: str) -> None: ...
    def hold_file_dialog(self, dialog: Gtk.FileDialog | None) -> None: ...
    def get_application(self) -> Gtk.Application: ...
    # A recovered draft is a second document, so it needs somewhere to go
    # when this window is already holding one.  Restoring it in place would
    # overwrite whatever the writer just opened.
    def new_window(self) -> DocumentHost: ...


class DocumentController:
    """Owns where the document is, and every way it reaches or leaves disk."""

    def __init__(self, window: DocumentHost) -> None:
        self._win = window

        # ── The document ─────────────────────────────────────────────────────
        # The Markdown itself.  Inside the bundle's temp dir when one is open.
        self.file_path:     Path | None = None
        # Where the build writes its PDF.  Export PDF re-points this.
        self.output_path:   Path | None = None
        # The .pres bundle the writer thinks they are editing, if any.
        self.pres_path:     Path | None = None
        # Where that bundle is unpacked while it is open.
        self.pres_temp_dir: Path | None = None
        # Whether the buffer has moved on from what is on disk.
        self.modified:      bool        = False
        # How the file stores its text, and so how a save writes it.
        self.stored:        TextFormat  = TextFormat()

        #: Its autosaves.
        self.recovery = DraftRecovery(window, self)
        #: Whether another program has changed it.
        self.disk = DiskWatch(lambda: self.display_path, self.check_disk)

        #: The web sites it may load pictures from.
        self.web = WebPictures(window, self)
        #: Where to save it, when that has to be asked.
        self.chooser = SaveAs(window, self)
        #: What writes a bundle, without holding up the window.
        self.packer = BundlePacker()
        #: The text that is on its way to the disk, if any.
        self.saving: str | None = None
        # What waits for it to get there.
        self._after_saving: list[Callable[[], None]] = []
        # The first build after an open, deferred by one idle cycle.
        self._initial_convert_source: int | None = None

    # ── Where the document is ─────────────────────────────────────────────────

    @property
    def display_path(self) -> Path | None:
        """What the writer thinks they are editing: the bundle, else the file."""
        return self.pres_path or self.file_path

    @property
    def display_name(self) -> str:
        """The document's name for the title bar, or "Untitled"."""
        display = self.display_path
        return display.name if display else UNTITLED

    @property
    def base_dir(self) -> Path | None:
        """The directory relative image sources resolve against."""
        return self.file_path.parent if self.file_path else None

    def shut_down(self) -> None:
        """
        Release what outlives a closed window: timers and the file watch.

        A bundle still being packed is waited for.  Changes that are not
        saved by now were discarded, and so is their autosave.
        """
        self.packer.finish()
        if self.modified:
            self.recovery.forget()
        if self._initial_convert_source is not None:
            GLib.source_remove(self._initial_convert_source)
            self._initial_convert_source = None
        self.disk.stop()

    # ── Changes made elsewhere ────────────────────────────────────────────────
    #
    # If the writer has no unsaved changes here, the new version is simply
    # loaded (and Ctrl+Z brings the old one back).  If they do, a banner says
    # so and offers Reload; and Save asks before writing over the other
    # program's changes.

    def attach_disk_banner(self, banner) -> None:
        """Take the banner that reports outside changes, and its one button."""
        self.disk.attach_banner(banner, self._on_disk_banner_button)

    def check_disk(self, *_args) -> None:
        """
        Look at the file on disk, and act if another program changed it.

        Called when the file watch fires and whenever the window comes back
        into focus, because not every folder can be watched.
        """
        if self.packer.busy or not self.disk.changed():
            return                      # what changed it may be this window
        name = self.display_name
        if not self.disk.exists():
            self.disk.show_banner(
                f"“{name}” was deleted or moved by another program", "Save")
        elif self.modified:
            self.disk.show_banner(
                f"“{name}” was changed by another program", "Reload")
        else:
            # Nothing here would be lost, so just show the newer version.
            self.reload_from_disk()
            if not self.disk.changed():        # else it could not be read
                self._win.show_toast(
                    _("“{name}” was changed by another program").format(name=name))

    def _on_disk_banner_button(self) -> None:
        if self.disk.exists():
            self.reload_from_disk()
        else:
            self.save()                 # put the file back where it was

    def reload_from_disk(self) -> None:
        """
        Replace the editor's text with the file on disk.

        For a Markdown file this is one undoable step, so Ctrl+Z gets the
        writer's own version back if Reload was the wrong choice.
        """
        win = self._win
        if self.pres_path is not None:
            self.open_pres_file(self.pres_path, offer_theme=False)
            return
        path = self.file_path
        if path is None:
            return
        read = self._read(path)
        if read is None:
            return
        text, self.stored = read
        cursor = win.editor.get_cursor_offset()
        win.editor.set_text_as_user_action(text)
        win.editor.place_cursor_at_offset(cursor)
        win.clock.document_replaced(text)
        self.modified = False
        self.recovery.forget()
        win.set_document_title(path.name)
        self.disk.remember()
        win.builds.trigger()

    # ── Unsaved changes ───────────────────────────────────────────────────────

    def check_unsaved(self, action: Callable[[], None]) -> None:
        """Run *action*, asking first if the document has unsaved changes."""
        if not self.modified:
            action()
            return
        self.show_unsaved_dialog(on_save=action, on_discard=action)

    def show_unsaved_dialog(self, on_save: Callable[[], None],
                            on_discard: Callable[[], None]) -> None:
        """
        Ask what to do with the unsaved changes, then go on.

        *on_save* waits for the write: a document that has never been saved
        only opens the Save As chooser, and closing the window or replacing
        the buffer then would lose the file it promised to write.

        Discard leaves ``modified`` as it is.  Whatever *on_discard* does
        next — close the window, load another file — settles it.  If that
        never happens (a file chooser is cancelled), the words are still here
        and still unsaved, and closing must ask again.

        Nothing is asked while exactly these words are being saved; that only
        has to finish.  Words typed during a save are asked about after it.
        """
        def saved() -> None:
            self.check_unsaved(on_save)

        if self.saving is not None and self.saving == self._win.editor.get_text():
            self._after_saving.append(saved)
            return
        ask_save_changes(self._win, self.display_name,
                         on_save=lambda: self.save(on_done=saved),
                         on_discard=on_discard)

    # ── Opening ───────────────────────────────────────────────────────────────

    def open_file(self, path: Path) -> None:
        """Open a Markdown file or a bundle, asking if it is open already."""
        win = self._win
        try:
            path = path.resolve(strict=True)
        except (OSError, RuntimeError) as e:
            win.show_error(_("Cannot open file: {error}").format(error=e))
            return

        load = (self.open_pres_file if path.suffix.lower() == ".pres"
                else self.load_into_editor)
        if self._already_open_elsewhere(path):
            ask_open_anyway(win, path.name, lambda: load(path))
            return
        load(path)

        # A newer autosave of this file means the last session ended before
        # it was saved.  Asked on idle, once the document is on screen.
        GLib.idle_add(self.recovery.check_after_open, path)

    def _already_open_elsewhere(self, path: Path) -> bool:
        """True when another window of this app already holds *path*."""
        win = self._win
        is_pres = path.suffix.lower() == ".pres"
        for other in win.get_application().get_windows():
            if other is win or not isinstance(other, type(win)):
                continue
            docs = other.documents
            if (docs.pres_path if is_pres else docs.file_path) == path:
                return True
        return False

    def load_into_editor(self, path: Path) -> None:
        """Read *path* into the editor and start the first build."""
        read = self._read(path)
        if read is None:
            return
        # A file from outside the unpacked bundle is a document of its own,
        # so the bundle is let go.  Kept, it would have the next build pack
        # this file's folder into the old .pres.
        if pres_folder.holds(self.pres_temp_dir, path):
            self._show(path, read, self.pres_path, self.pres_temp_dir)
        else:
            self._show(path, read)

    def _read(self, path: Path) -> tuple[str, TextFormat] | None:
        """*path* as text, or None after saying why it cannot be read."""
        try:
            return read_text(path)
        except (OSError, NotTextError) as e:
            self._win.show_error(_("Could not open file: {error}").format(error=e))
            return None

    def _show(self, path: Path, read: tuple[str, TextFormat],
              pres_path: Path | None = None, folder: Path | None = None) -> None:
        """Make what was *read* from *path* this window's document."""
        win = self._win
        text, self.stored = read

        # This window moves on.  What was unsaved in it was discarded, and a
        # nameless draft is not coming back here.
        self.packer.finish()
        if self.modified:
            self.recovery.forget()
        self.recovery.forget_draft()

        if folder != self.pres_temp_dir:
            pres_folder.remove(self.pres_temp_dir)
        self.pres_path     = pres_path
        self.pres_temp_dir = folder
        self.file_path   = path
        self.output_path = path.with_suffix(".pdf")
        self.web.document_opened()
        win.editor.set_base_path(path)
        win.editor.set_text(text)
        # set_text() is not an edit, so the clock is told outright.  It brings
        # everything that shows the document up to it, starting at slide 1.
        win.clock.document_replaced(text, slide=0)
        self.modified = False
        self.disk.remember()
        display = self.pres_path or path        # known: file_path is *path*
        win.set_document_title(display.name)
        save_recent_file(display)
        win.opening.refresh_recent()
        if self.stored.guessed:
            win.show_toast(encoding_warning(display.name), timeout=0)

        # One idle cycle later, when the window is on screen.
        if self._initial_convert_source is not None:
            GLib.source_remove(self._initial_convert_source)
        self._initial_convert_source = GLib.idle_add(self._deferred_initial_convert)

    def _deferred_initial_convert(self) -> bool:
        self._initial_convert_source = None
        self._win.builds.trigger()
        return GLib.SOURCE_REMOVE

    def restore_autosave(self, text: str) -> None:
        """Put a recovered draft back in the editor, still unsaved."""
        win = self._win
        win.editor.set_text(text)
        win.clock.document_replaced(text)
        self.modified = True
        win.set_document_title(self.display_name + " •")
        win.builds.trigger()

    # ── Saving ────────────────────────────────────────────────────────────────

    def save(self, on_done=None) -> bool:
        """
        Write the document, and rebuild only if asked to on every save.

        A build takes seconds, and Ctrl+S must not.  The strip already shows
        the slide, and the status chip says when the PDF has fallen behind,
        so the build is something you ask for — from the chip, Ctrl+Return,
        Present, or an export.

        *on_done* runs once the document is on disk, which is **not** always
        before this returns: a document that has never been saved has to ask
        for a filename first.  It never runs if the save is cancelled or
        fails.  The return value only says the save has not already failed;
        anything that must not happen until the file exists belongs in
        *on_done*.
        """
        return self.write_document(on_done=lambda: self.after_save(on_done))

    def after_save(self, on_done: Callable[[], None] | None) -> None:
        """Build, if every save should, and go on."""
        if self._win.prefs.auto_convert:
            self._win.builds.trigger()
        if on_done is not None:
            on_done()

    def write_document(self, on_done=None, overwrite: bool = False) -> bool:
        """
        Write the document to disk.  Never builds.

        *on_done* runs after the write lands — see :meth:`save` for why it
        cannot simply be the next statement at the call site.  If another
        program has changed the file since it was opened, the writer is
        asked first, unless *overwrite* says they already were.

        A bundle is packed on a thread, so it is not saved yet when this
        returns; until it is, the document counts as unsaved.
        """
        win  = self._win
        path = self.file_path
        if path is None:
            return self.save_as_dialog(on_done=on_done)
        if not overwrite and self.disk.changed() and self.disk.exists():
            self._ask_overwrite(on_done)
            return True
        text = win.editor.get_text()
        try:
            self.stored = self.stored.fitting(text)
            write_file(path, self.stored.encode(text))
            if self.pres_path:
                self.pack_pres(overwrite=True, on_done=lambda error, stamp:
                               self.saved(text, error, stamp, on_done))
                self.saving = text if self.packer.busy else None
                return True
        except OSError as e:
            win.show_error(_("Could not save: {error}").format(error=e))
            return False
        self.saved(text, None, None, on_done)
        return True

    def saved(self, text: str, error: Exception | None,
              stamp: Stamp | None = None,
              on_done: Callable[[], None] | None = None) -> None:
        """
        *text* has reached the disk, or did not because of *error*.

        What was typed in the meantime is still unsaved.  *stamp* is what a
        bundle looked like once it was packed.
        """
        waiting: list[Callable[[], None]] = []
        if self.saving is None or self.saving is text:
            self.saving = None
            waiting, self._after_saving = self._after_saving, []
        if error is not None:
            self._win.show_error(_("Could not save: {error}").format(error=error))
            return
        self.modified = self._win.editor.get_text() != text
        self._win.set_document_title(
            self.display_name + (" •" if self.modified else ""))
        if not self.modified:
            self.recovery.forget()
        self.disk.remember(stamp)
        for go_on in ([on_done] if on_done else []) + waiting:
            go_on()

    def _ask_overwrite(self, on_done: Callable[[], None] | None) -> None:
        """Ask before a save writes over changes another program made."""
        ask_overwrite(
            self._win, self.display_name,
            on_save=lambda: self.write_document(on_done=on_done, overwrite=True),
            on_reload=self.reload_from_disk)

    def save_as_dialog(self, on_done=None) -> bool:
        """Ask where to save, then save there.  See :meth:`save`."""
        self.chooser.ask(on_done)
        return True

    def save_as_markdown(self, path: Path, on_done=None) -> None:
        """Save as a plain .md at *path*, with the files the deck uses."""
        self.chooser.to_markdown(path, on_done)

    def setup_pres_save(self, pres_path: Path,
                        on_done: Callable[[], None] | None = None) -> None:
        """Save as a .pres bundle at *pres_path*, with the files it uses."""
        self.chooser.to_bundle(pres_path, on_done)

    def move_to(self, path: Path, pres_path: Path | None, folder: Path | None,
                stored: TextFormat) -> None:
        """The document is at *path* from now on: Save as has written it there."""
        self.file_path     = path
        self.pres_path     = pres_path
        self.pres_temp_dir = folder
        self.output_path   = path.with_suffix(".pdf")
        self.stored        = stored
        self._win.editor.set_base_path(path)
        self.web.document_moved()

    # ── .pres bundles ─────────────────────────────────────────────────────────

    def open_pres_file(self, pres_path: Path, offer_theme: bool = True) -> None:
        """
        Unpack a .pres bundle into a working folder and open its slides.md.

        If the deck brought a theme that is not installed here, the writer is
        offered the chance to install it (*offer_theme*); until then the deck
        uses its own copy.
        """
        win = self._win
        # The document that is open now keeps its own folder until this one
        # has been read: a damaged bundle must not cost the writer the other.
        folder = self.make_pres_folder()
        if folder is None:
            return
        try:
            pres_folder.unpack(pres_path, folder)
        except pres_folder.UNPACK_ERRORS as e:
            win.show_error(_("Could not open '{name}': {error}").format(
                name=pres_path.name, error=e))
            pres_folder.remove(folder)
            return
        md_path = folder / bundle.SLIDES_NAME
        if not md_path.exists():
            win.show_error(_("Invalid .pres file: 'slides.md' not found inside."))
            pres_folder.remove(folder)
            return
        read = self._read(md_path)
        if read is None:
            pres_folder.remove(folder)
            return
        self._show(md_path, read, pres_path, folder)
        self.packer.opened(pres_path, folder)
        if offer_theme:
            offer_carried_theme(win, folder)

    def make_pres_folder(self) -> Path | None:
        """A new working folder, or None after saying why there is not one."""
        try:
            return pres_folder.make_folder()
        except OSError as e:
            self._win.show_error(
                _("Could not create temp directory: {error}").format(error=e))
            return None

    def pack_pres(self, overwrite: bool = False,
                  on_done: Packed | None = None) -> None:
        """
        Re-pack the working folder into the .pres file.

        Every file in the folder goes back in (see slides/bundle.pack), so a
        logo at the top, pictures in subfolders of assets/ and the deck's
        own theme all survive a save.

        A build re-packs the bundle to carry its new PDF.  If another program
        has changed the bundle since, that is left alone: only a save, which
        has already asked, may write over it (*overwrite*).  A save also has
        to know how it went, which *on_done* is told once it is packed.
        """
        pres_path = self.pres_path
        if not pres_path or not self.file_path:
            return
        # Only the bundle's own working folder is ever packed.  Any other
        # folder is somewhere the writer keeps other files, and packing it
        # would put all of them in the bundle, in place of the deck.
        if not pres_folder.holds(self.pres_temp_dir, self.file_path):
            log.warning("Not re-packing %s: %s is not inside its working folder",
                        pres_path.name, self.file_path)
            if overwrite:
                raise OSError(_("the bundle's working folder is gone"))
            return
        if not overwrite and self.disk.changed() and self.disk.exists():
            return

        def packed(error: Exception | None, stamp: Stamp | None) -> None:
            if error is not None:
                log.warning("Could not write .pres bundle: %s", error)
            elif self.pres_path == pres_path:
                self.disk.note_write(stamp)     # this window's own write
            if on_done is not None:
                on_done(error, stamp)

        self.packer.pack(pres_path, self.file_path, packed, theme_text=(
            self._win.editor.get_text() if overwrite else None))

    def cleanup_pres_temp(self) -> None:
        """Remove the unpacked bundle and forget where it came from."""
        self.discard_pres_temp()
        self.pres_path = None

    def discard_pres_temp(self) -> None:
        """Remove the unpacked bundle, keeping the path it came from."""
        self.packer.finish()
        pres_folder.remove(self.pres_temp_dir)
        self.pres_temp_dir = None
