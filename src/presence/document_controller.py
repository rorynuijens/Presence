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
import os
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Gio, GLib

from . import pres_folder
from .app_utils import make_file_filter, make_filter_store
from .carried_theme import offer_carried_theme
from .disk_watch import DiskWatch
from .document_questions import (ask_open_anyway, ask_overwrite,
                                 ask_save_changes)
from .draft_recovery import DraftRecovery
from .i18n import _
from .session import delete_recovery_file, save_recent_file
from .slides import bundle

if TYPE_CHECKING:                       # imported for the annotations only
    from .build_coordinator import BuildCoordinator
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

        #: Its autosaves.
        self.recovery = DraftRecovery(window, self)
        #: Whether another program has changed it.
        self.disk = DiskWatch(lambda: self.display_path, self.check_disk)

        # Set while a Save As chooser is open: what to run once the document
        # actually reaches disk.
        self._save_as_done: Callable[[], None] | None = None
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
        """Release what outlives a closed window: timers and the file watch."""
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
        if not self.disk.changed():
            return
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
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as e:
            win.show_error(_("Could not reload: {error}").format(error=e))
            return
        cursor = win.editor.get_cursor_offset()
        win.editor.set_text_as_user_action(text)
        win.editor.place_cursor_at_offset(cursor)
        win.clock.document_replaced(text)
        self.modified = False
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
        """
        ask_save_changes(self._win, self.display_name,
                         on_save=lambda: self.save(on_done=on_save),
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
        win = self._win
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as e:
            win.show_error(_("Could not open file: {error}").format(error=e))
            return

        # This window has moved on to a real document; whatever nameless
        # draft it was autosaving is not coming back here.
        self.recovery.forget_draft()

        # A file from outside the unpacked bundle is a document of its own,
        # so the bundle is let go.  Kept, it would have the next build pack
        # this file's folder into the old .pres.
        if self.pres_temp_dir and not pres_folder.holds(self.pres_temp_dir, path):
            self.cleanup_pres_temp()

        self.file_path   = path
        self.output_path = path.with_suffix(".pdf")
        win.editor.set_base_path(path)
        win.editor.set_text(text)
        # set_text() suppresses the editor's change signals — a replaced
        # buffer is not an edit — so the clock is told outright.  It brings
        # the strip, the inspector, the word count and the header chip up to
        # this document and starts its first render, at slide 1.
        win.clock.document_replaced(text, slide=0)
        self.modified = False
        self.disk.remember()
        display = self.pres_path or path        # known: file_path is *path*
        win.set_document_title(display.name)
        save_recent_file(display)
        win.opening.refresh_recent()

        # Defer the initial conversion by one idle cycle so the window is
        # fully realised before WeasyPrint starts.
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
        def _saved() -> None:
            if self._win.prefs.auto_convert:
                self._win.builds.trigger()
            if on_done is not None:
                on_done()

        return self.write_document(on_done=_saved)

    def write_document(self, on_done=None, overwrite: bool = False) -> bool:
        """
        Write the document to disk.  Never builds.

        *on_done* runs after the write lands — see :meth:`save` for why it
        cannot simply be the next statement at the call site.  If another
        program has changed the file since it was opened, the writer is
        asked first, unless *overwrite* says they already were.
        """
        win  = self._win
        path = self.file_path
        if path is None:
            return self.save_as_dialog(on_done=on_done)
        if not overwrite and self.disk.changed() and self.disk.exists():
            self._ask_overwrite(on_done)
            return True
        try:
            text = win.editor.get_text()
            path.write_text(text, encoding="utf-8")
            if self.pres_path:
                # A save refreshes the bundle's copy of its theme; a build's
                # re-pack does not need to, since the theme has not moved.
                try:
                    bundle.carry_theme(path.parent, text)
                except OSError as e:
                    log.warning("Could not copy the theme into the bundle: %s", e)
                self.pack_pres(overwrite=True)
            self.modified = False
            display = self.pres_path or path
            win.set_document_title(display.name)
            # The saved file is newer than any autosave of it.
            delete_recovery_file(display)
            # The draft has a home now, so the nameless copy of it is not a
            # safety net; it is a duplicate that would be offered back as if
            # it were lost.
            self.recovery.forget_draft()
            self.disk.remember()
        except OSError as e:
            win.show_error(_("Could not save: {error}").format(error=e))
            return False
        if on_done is not None:
            on_done()
        return True

    def _ask_overwrite(self, on_done: Callable[[], None] | None) -> None:
        """Ask before a save writes over changes another program made."""
        ask_overwrite(
            self._win, self.display_name,
            on_save=lambda: self.write_document(on_done=on_done, overwrite=True),
            on_reload=self.reload_from_disk)

    def save_as_dialog(self, on_done=None) -> bool:
        win = self._win
        dialog = Gtk.FileDialog()
        dialog.set_title(_("Save as"))
        dialog.set_filters(make_filter_store(
            make_file_filter(_("Presence bundle"), "*.pres"),
            make_file_filter(_("Markdown files"), "*.md"),
        ))
        if self.pres_path:
            dialog.set_initial_file(Gio.File.new_for_path(str(self.pres_path)))
        win.hold_file_dialog(dialog)
        # Held rather than passed, because the answer comes back through a
        # GTK callback.  Whoever is waiting on this save waits here.
        self._save_as_done = on_done
        dialog.save(win, None, self._on_save_as_response)
        return True

    def _on_save_as_response(self, dialog, result) -> None:
        win = self._win
        win.hold_file_dialog(None)
        # Claim the continuation up front: every path out of here either runs
        # it or drops it, and none may leave it behind for the next save.
        on_done, self._save_as_done = self._save_as_done, None
        try:
            gfile = dialog.save_finish(result)
        except GLib.Error:
            return                      # cancelled — nothing was written
        path_str = gfile.get_path()
        if not path_str:
            return
        path = Path(path_str)
        if not path.suffix:
            path = path.with_suffix(".pres")
        if not os.access(path.parent, os.W_OK):
            win.show_error(_("Cannot write to '{parent}' — permission denied.").format(
                parent=path.parent))
            return

        if path.suffix.lower() == ".pres":
            self.setup_pres_save(path, on_done=on_done)
        else:
            self._save_as_markdown(path, on_done=on_done)

    def _save_as_markdown(self, path: Path, on_done=None) -> None:
        """
        Save a bundle out as a plain .md, taking its files with it.

        A .pres keeps its pictures in a temporary folder beside the
        Markdown.  That folder goes away when the bundle is let go, so
        everything the deck points at is copied next to the new .md first:
        assets/, the logo, its stylesheet, its own theme.
        """
        win = self._win
        was_draft = self.file_path is None
        if self.pres_path and self.file_path:
            pres_folder.copy_out(win.editor.get_text(), self.file_path.parent,
                                 path.parent)

        old_pres_temp = self.pres_temp_dir
        self.pres_path     = None
        self.pres_temp_dir = None
        self.file_path     = path
        self.output_path   = path.with_suffix(".pdf")
        win.editor.set_base_path(path)
        if was_draft:
            self._adopt_draft_pictures()
        self.save(on_done=on_done)
        pres_folder.remove(old_pres_temp)

    def _adopt_draft_pictures(self) -> None:
        """
        Bring a first-time-saved draft's pictures into its new folder.

        A saved deck may only read its own folder, so pictures a draft
        pointed at elsewhere on disk are copied into assets/ first.
        """
        win = self._win
        if win.editor.adopt_outside_pictures():
            win.clock.document_replaced(win.editor.get_text())

    # ── .pres bundles ─────────────────────────────────────────────────────────

    def open_pres_file(self, pres_path: Path, offer_theme: bool = True) -> None:
        """
        Unpack a .pres bundle into a working folder and open its slides.md.

        If the deck brought a theme that is not installed here, the writer is
        offered the chance to install it (*offer_theme*); until then the deck
        uses its own copy.
        """
        win = self._win
        self.cleanup_pres_temp()
        folder = self._make_pres_folder()
        if folder is None:
            return
        self.pres_temp_dir = folder
        try:
            pres_folder.unpack(pres_path, folder)
        except pres_folder.UNPACK_ERRORS as e:
            win.show_error(_("Could not open '{name}': {error}").format(
                name=pres_path.name, error=e))
            self.cleanup_pres_temp()
            return
        md_path = folder / bundle.SLIDES_NAME
        if not md_path.exists():
            win.show_error(_("Invalid .pres file: 'slides.md' not found inside."))
            self.cleanup_pres_temp()
            return
        self.pres_path = pres_path
        self.load_into_editor(md_path)
        if offer_theme:
            offer_carried_theme(win, folder)

    def _make_pres_folder(self) -> Path | None:
        """A new working folder, or None after saying why there is not one."""
        try:
            return pres_folder.make_folder()
        except OSError as e:
            self._win.show_error(
                _("Could not create temp directory: {error}").format(error=e))
            return None

    def pack_pres(self, overwrite: bool = False) -> None:
        """
        Re-pack the working folder into the .pres file.

        Every file in the folder goes back in (see slides/bundle.pack), so a
        logo at the top, pictures in subfolders of assets/ and the deck's
        own theme all survive a save.

        A build re-packs the bundle to carry its new PDF.  If another program
        has changed the bundle since, that is left alone: only a save, which
        has already asked, may write over it (*overwrite*).
        """
        if not self.pres_path or not self.file_path:
            return
        # Only the bundle's own working folder is ever packed.  Any other
        # folder is somewhere the writer keeps other files, and packing it
        # would put all of them in the bundle, in place of the deck.
        if not pres_folder.holds(self.pres_temp_dir, self.file_path):
            log.warning("Not re-packing %s: %s is not inside its working folder",
                        self.pres_path.name, self.file_path)
            return
        if not overwrite and self.disk.changed() and self.disk.exists():
            return
        if pres_folder.pack(self.pres_path, self.file_path):
            # That was this window's own write, not another program's.
            self.disk.note_write()

    def cleanup_pres_temp(self) -> None:
        """Remove the unpacked bundle and forget where it came from."""
        self.discard_pres_temp()
        self.pres_path = None

    def discard_pres_temp(self) -> None:
        """Remove the unpacked bundle, keeping the path it came from."""
        pres_folder.remove(self.pres_temp_dir)
        self.pres_temp_dir = None

    def setup_pres_save(self, pres_path: Path,
                        on_done: Callable[[], None] | None = None) -> None:
        """
        Start saving the document as a .pres bundle at *pres_path*.

        Makes a new working folder and fills it with what the deck uses:
        everything from the old bundle, or, from a loose .md, assets/ and
        each file the deck points at.
        """
        win = self._win
        was_draft  = self.file_path is None
        old_folder = self.pres_temp_dir
        folder = self._make_pres_folder()
        if folder is None:
            return
        pres_folder.fill(folder, win.editor.get_text(), self.file_path,
                         old_folder)
        self.pres_temp_dir = folder
        self.pres_path     = pres_path
        self.file_path     = folder / bundle.SLIDES_NAME
        self.output_path   = folder / "slides.pdf"
        win.editor.set_base_path(self.file_path)
        if was_draft:
            self._adopt_draft_pictures()
        self.save(on_done=on_done)
        pres_folder.remove(old_folder)
