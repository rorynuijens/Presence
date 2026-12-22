"""
document_controller.py — The document as a file on disk.

Opening, saving, saving-as, autosaving, the unsaved-changes question and the
`.pres` bundle, in one place.  All of it is about the Markdown; none of it is
about the build, which is :mod:`build_coordinator`'s subject.

Three things are worth keeping in view while reading this:

*  **This owns where the document is.**  ``file_path``, ``output_path``,
   ``pres_path``, ``pres_temp_dir`` and ``modified`` live here, not on the
   window.  They used to be window attributes that this class reached in and
   wrote, which meant the window and both other controllers could each move
   the document and none of them owned it.  The window asks
   (``self._documents.file_path``); nothing writes these but this class.
*  **Save never builds.**  Writing the file and producing a PDF are separate
   verbs, and conflating them is what used to put seconds between Ctrl+S and
   being able to type again.  ``save()`` converts afterwards only when the
   writer has asked for that in Settings.
*  **A .pres bundle is a directory pretending to be a file.**  ``file_path``
   is always the Markdown inside it, ``pres_path`` the bundle the writer
   thinks they are editing; the title, the recent list and the recovery key
   all follow ``pres_path`` when there is one — which is what
   ``display_path`` answers.
"""

from __future__ import annotations

import logging
import os
import shutil
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path
from uuid import uuid4
from typing import TYPE_CHECKING, Protocol

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw, Gio, GLib

from .i18n import _
from .app_utils import make_file_filter, make_filter_store
from .slides import bundle
from .slides.archive import (ArchiveRefused, PRES_MAX_BYTES,
                             PRES_MAX_ENTRIES, safe_extract)
from .slides.theme_loader import (deck_theme, install_theme,
                                  load_all_themes, ThemeExistsError)
from .session import (save_recent_file,
                      delete_recovery_file, recovery_path_for, recovery_dir,
                      untitled_recovery_path, list_untitled_recoveries,
                      delete_untitled_recovery)

if TYPE_CHECKING:                       # imported for the annotations only
    from .build_coordinator import BuildCoordinator
    from .editor import Editor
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
    documents:      "DocumentController"
    clock:          SettleClock
    prefs:          "PresentationPrefs"

    def show_toast(self, message: str, timeout: int = ...,
                   button: str | None = ..., on_button=...) -> None: ...
    def show_error(self, message: str) -> None: ...
    # A theme installed from a bundle has to appear in the theme list.
    def refresh_themes(self) -> None: ...
    def set_document_title(self, name: str) -> None: ...
    def hold_file_dialog(self, dialog: Gtk.FileDialog | None) -> None: ...
    def refresh_recent_actions(self) -> None: ...
    def get_application(self) -> Gtk.Application: ...
    # A recovered draft is a second document, so it needs somewhere to go
    # when this window is already holding one.  Restoring it in place would
    # overwrite whatever the writer just opened.
    def new_window(self) -> "DocumentHost": ...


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

        # This draft's own name in the recovery directory, for as long as it
        # has no name of its own on disk.  Every unsaved document used to
        # share one file, so two windows overwrote each other every thirty
        # seconds — see session.untitled_recovery_path().
        self._untitled_token = uuid4().hex[:12]

        # Set while a Save As chooser is open: what to run once the document
        # actually reaches disk.
        self._save_as_done = None
        # The first build after an open, deferred by one idle cycle.
        self._initial_convert_source: int | None = None

        # ── Changes made elsewhere ───────────────────────────────────────────
        # What the file looked like on disk when this window last read or
        # wrote it, as (modified time, size).  A different answer later means
        # another program — git, another editor — has changed it.
        self._disk_stamp:   tuple[int, int] | None = None
        self._monitor:      Gio.FileMonitor | None = None
        self._watched:      Path | None            = None
        self._disk_source:  int | None             = None
        # The banner that says so, handed over by the window that packs it.
        self._disk_banner = None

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
        if self._disk_source is not None:
            GLib.source_remove(self._disk_source)
            self._disk_source = None
        self._unwatch()

    # ── Changes made elsewhere ────────────────────────────────────────────────
    #
    # A deck written in Markdown is often edited outside Presence too: in a
    # git checkout, or in another editor.  This watches the file and notices
    # when it changes.  If the writer has no unsaved changes here, the new
    # version is simply loaded (and Ctrl+Z brings the old one back).  If they
    # do, a banner says so and offers Reload; and Save asks before writing
    # over the other program's changes.

    def attach_disk_banner(self, banner) -> None:
        """Take the banner that reports outside changes, and its one button."""
        self._disk_banner = banner
        banner.connect("button-clicked", self._on_disk_banner_button)

    @staticmethod
    def _stamp_of(path: Path | None) -> tuple[int, int] | None:
        """(modified time, size) for *path*, or None if it is not there."""
        if path is None:
            return None
        try:
            st = path.stat()
        except OSError:
            return None
        return st.st_mtime_ns, st.st_size

    def changed_on_disk(self) -> bool:
        """True when the file is not what this window last read or wrote."""
        if self._disk_stamp is None:
            return False
        return self._stamp_of(self.display_path) != self._disk_stamp

    def _remember_disk(self) -> None:
        """Note the file as it is now, and watch it from here on."""
        path = self.display_path
        self._disk_stamp = self._stamp_of(path)
        self._set_disk_banner(None)
        if path != self._watched:
            self._watch(path)

    def _watch(self, path: Path | None) -> None:
        self._unwatch()
        self._watched = path
        if path is None:
            return
        try:
            self._monitor = Gio.File.new_for_path(str(path)).monitor_file(
                Gio.FileMonitorFlags.WATCH_MOVES, None)
        except GLib.Error as e:
            # Some folders cannot be watched (a portal path, say).  Save
            # still checks the file before writing, and so does coming back
            # to the window, so nothing is lost but the early warning.
            log.info("Not watching %s: %s", path, e)
            return
        self._monitor.connect("changed", self._on_monitor_changed)

    def _unwatch(self) -> None:
        if self._monitor is not None:
            self._monitor.cancel()
            self._monitor = None
        self._watched = None

    def _on_monitor_changed(self, *_) -> None:
        # One save in another program is often several events in a row
        # (write, then rename, then attribute change).  Wait for them to
        # stop before looking.
        if self._disk_source is not None:
            GLib.source_remove(self._disk_source)
        self._disk_source = GLib.timeout_add(300, self._on_disk_settled)

    def _on_disk_settled(self) -> bool:
        self._disk_source = None
        self.check_disk()
        return GLib.SOURCE_REMOVE

    def check_disk(self, *_args) -> None:
        """
        Look at the file on disk, and act if another program changed it.

        Called when the file watch fires and whenever the window comes back
        into focus, because not every folder can be watched.
        """
        if not self.changed_on_disk():
            return
        name = self.display_name
        if self._stamp_of(self.display_path) is None:
            self._set_disk_banner(
                f"“{name}” was deleted or moved by another program", "Save")
        elif self.modified:
            self._set_disk_banner(
                f"“{name}” was changed by another program", "Reload")
        else:
            # Nothing here would be lost, so just show the newer version.
            self.reload_from_disk()
            self._win.show_toast(_("“{name}” was changed by another program").format(name=name))

    def _set_disk_banner(self, title: str | None, button: str = "") -> None:
        banner = self._disk_banner
        if banner is None:
            return
        if title is None:
            banner.set_revealed(False)
            return
        banner.set_title(title)
        banner.set_button_label(button)
        banner.set_revealed(True)

    def _on_disk_banner_button(self, banner) -> None:
        if self._stamp_of(self.display_path) is None:
            self.save()                 # put the file back where it was
        else:
            self.reload_from_disk()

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
        self._remember_disk()
        win.builds.trigger()

    # ── Unsaved changes ───────────────────────────────────────────────────────

    def check_unsaved(self, action) -> None:
        """Run *action*, asking first if the document has unsaved changes."""
        if not self.modified:
            action()
            return
        self.show_unsaved_dialog(on_save=action, on_discard=action)

    def show_unsaved_dialog(self, on_save, on_discard) -> None:
        win = self._win
        dialog = Adw.AlertDialog(
            heading=_('Save changes to "{display_name}"?').format(display_name=self.display_name),
            body=_("Your changes will be lost if you don't save them."),
        )
        dialog.add_response("cancel",  _("Cancel"))
        dialog.add_response("discard", _("Discard"))
        dialog.add_response("save",    _("Save"))
        dialog.set_response_appearance("discard", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_response_appearance("save",    Adw.ResponseAppearance.SUGGESTED)
        # HIG: default to the safe (least destructive) action (#21)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")

        def _on_response(_dlg, response):
            if response == "save":
                # Not save() then on_save(): for a document that has never
                # been saved, save() only opens the Save As chooser, so
                # running the continuation here would close the window — or
                # replace the buffer — while the file it promised to write is
                # still an unanswered dialog.  on_save() waits for the write.
                self.save(on_done=on_save)
            elif response == "discard":
                # The flag stays as it is.  Whatever on_discard does next —
                # close the window, load another file — settles it.  If that
                # never happens (a file chooser is cancelled), the words are
                # still here and still unsaved, and closing must ask again.
                on_discard()

        dialog.connect("response", _on_response)
        dialog.present(win)

    # ── Opening ───────────────────────────────────────────────────────────────

    def open_file(self, path: Path) -> None:
        win = self._win
        try:
            path = path.resolve(strict=True)
        except (OSError, RuntimeError) as e:
            win.show_error(_("Cannot open file: {error}").format(error=e))
            return

        is_pres = path.suffix.lower() == ".pres"

        if self._already_open_elsewhere(path, is_pres):
            self._ask_open_anyway(path, is_pres)
            return

        if is_pres:
            self.open_pres_file(path)
        else:
            self.load_into_editor(path)

        # A newer autosave of this file means the last session ended before
        # it was saved.  Asked on idle, once the document is on screen.
        GLib.idle_add(self._check_recovery_after_open, path)

    def _already_open_elsewhere(self, path: Path, is_pres: bool) -> bool:
        """True when another window of this app already holds *path* (#88)."""
        win = self._win
        for other in win.get_application().get_windows():
            if other is win or not isinstance(other, type(win)):
                continue
            docs = other.documents
            held = docs.pres_path if is_pres else docs.file_path
            if held == path:
                return True
        return False

    def _ask_open_anyway(self, path: Path, is_pres: bool) -> None:
        win = self._win
        dialog = Adw.AlertDialog(
            heading=_("File already open"),
            body=_("'{name}' is already open in another window. Opening it "
                   "again may cause conflicts if both windows save."
                   ).format(name=path.name),
        )
        dialog.add_response("cancel", _("Cancel"))
        dialog.add_response("open",   _("Open anyway"))
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")

        def _on_response(_dlg, response):
            if response != "open":
                return
            if is_pres:
                self.open_pres_file(path)
            else:
                self.load_into_editor(path)

        dialog.connect("response", _on_response)
        dialog.present(win)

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
        delete_untitled_recovery(self._untitled_token)

        # A file from outside the unpacked bundle is a document of its own,
        # so the bundle is let go.  Kept, it would have the next build pack
        # this file's folder into the old .pres.
        if self.pres_temp_dir and not self._in_bundle(path):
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
        self._remember_disk()
        display = self.pres_path or path        # known: file_path is *path*
        win.set_document_title(display.name)
        save_recent_file(display)
        win.refresh_recent_actions()

        # Defer the initial conversion by one idle cycle so the window is
        # fully realised before WeasyPrint starts (#25 / #69).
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

    # ── Recovery ──────────────────────────────────────────────────────────────
    #
    # Autosave is a promise, and it used to be kept for only some documents.
    # A named document's recovery file is offered back by application.py, but
    # only the one that was open at the last exit, and only when the app is
    # launched with no file.  A document that was never named was offered
    # back by nothing at all: recovery_path_for() keys on a path and a draft
    # has none, so the toast said "Autosaved" over a file no code would read.
    # Both gaps are closed here rather than in application.py.

    def _check_recovery_after_open(self, path: Path) -> bool:
        """Offer an autosave of the document that just opened, if it is newer."""
        if self.display_path != path:
            return GLib.SOURCE_REMOVE          # the open did not land
        recovery = recovery_path_for(path)
        try:
            if recovery.stat().st_mtime <= path.stat().st_mtime:
                return GLib.SOURCE_REMOVE
        except OSError:
            return GLib.SOURCE_REMOVE

        def _restore() -> None:
            try:
                self.restore_autosave(recovery.read_text(encoding="utf-8"))
            except OSError as e:
                self._win.show_error(_("Could not read the autosave: {error}").format(error=e))

        dialog = Adw.AlertDialog(
            heading=_("Restore autosaved version?"),
            body=_("An autosave of '{name}' is newer than the saved file. "
                   "Restore it to avoid losing work?").format(name=path.name),
        )
        dialog.add_response("cancel",  _("Keep saved version"))
        dialog.add_response("restore", _("Restore autosave"))
        dialog.set_response_appearance("restore", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")
        dialog.connect(
            "response",
            lambda _dlg, response: _restore() if response == "restore" else None,
        )
        dialog.present(self._win)
        return GLib.SOURCE_REMOVE

    def pending_untitled_draft(self) -> Path | None:
        """
        The newest draft left behind that was never saved anywhere.

        This controller's own file is excluded — it is not lost, it is open.
        """
        mine = untitled_recovery_path(self._untitled_token)
        for draft in list_untitled_recoveries():
            if draft != mine:
                return draft
        return None

    def ask_restore_draft(self, draft: Path, on_settled=None) -> None:
        """
        Offer *draft* back, and let the writer discard it for good.

        Three answers rather than two, because a draft with no name has no
        document to compare itself against: the writer cannot check it later
        by opening the file it belongs to.  So "Not now" leaves it for the
        next launch, and discarding is a thing that has to be chosen.
        *on_settled* runs when the draft was not restored — it is what the
        caller was going to do instead.
        """
        win = self._win
        try:
            when = datetime.fromtimestamp(draft.stat().st_mtime)
        except OSError:
            return
        dialog = Adw.AlertDialog(
            heading=_("Restore unsaved draft?"),
            # Translators: {day} {month} is a date, "22 December"; {time}
            # is the time of day, "14:05".
            body=_("A draft that was never saved was left behind on {day} "
                   "{month} at {time}. Restore it, or discard it for good?"
                   ).format(day=when.day, month=f"{when:%B}",
                            time=f"{when:%H:%M}"),
        )
        dialog.add_response("later",   _("Not now"))
        dialog.add_response("discard", _("Discard draft"))
        dialog.add_response("restore", _("Restore"))
        dialog.set_response_appearance("discard", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_response_appearance("restore", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("restore")
        dialog.set_close_response("later")

        def _on_response(_dlg, response):
            if response == "restore":
                self._restore_draft(draft)
                return
            if response == "discard":
                try:
                    draft.unlink(missing_ok=True)
                except OSError as e:
                    log.warning("Could not discard draft %s: %s", draft, e)
            if on_settled is not None:
                on_settled()

        dialog.connect("response", _on_response)
        dialog.present(win)

    def _restore_draft(self, draft: Path) -> None:
        """Put *draft* in a window that is free to hold it."""
        win = self._win
        try:
            text = draft.read_text(encoding="utf-8")
        except OSError as e:
            win.show_error(_("Could not read the draft: {error}").format(error=e))
            return
        target = self
        if self.file_path is not None or win.editor.get_text().strip():
            # This window is already holding a document.  The draft is a
            # second one, so it gets a window rather than the writer's file.
            target = win.new_window().documents
        target.adopt_draft(text, draft)

    def adopt_draft(self, text: str, draft: Path) -> None:
        """Restore an unsaved draft here, and take over autosaving it."""
        mine = untitled_recovery_path(self._untitled_token)
        if draft != mine:
            try:
                draft.replace(mine)
            except OSError as e:
                # Not fatal: the next autosave writes *mine* anyway.  It only
                # means the old file is left to the sweep.
                log.warning("Could not take over draft %s: %s", draft, e)
        self.restore_autosave(text)

    # ── Saving ────────────────────────────────────────────────────────────────

    def save(self, on_done=None) -> bool:
        """
        Write the document, and rebuild only if asked to on every save.

        Saving used to always run a full PDF build, which put seconds between
        Ctrl+S and being able to type again.  The strip already shows the
        slide, and the status chip says when the PDF has fallen behind,
        so the build is now something you ask for — from the chip, Ctrl+Return,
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
        if not overwrite and self.changed_on_disk() \
                and self._stamp_of(self.display_path) is not None:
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
            # Delete any orphaned recovery file (fixes #59)
            delete_recovery_file(display)
            # The draft has a home now, so the nameless copy of it is not a
            # safety net any more — it is a duplicate waiting to be offered
            # back as if it were lost.
            delete_untitled_recovery(self._untitled_token)
            self._remember_disk()
        except OSError as e:
            win.show_error(_("Could not save: {error}").format(error=e))
            return False
        if on_done is not None:
            on_done()
        return True

    def _ask_overwrite(self, on_done) -> None:
        """Ask before a save writes over changes another program made."""
        dialog = Adw.AlertDialog(
            heading=_("Replace the changes to “{display_name}”?").format(display_name=self.display_name),
            body=(_("Another program changed this file after you opened it. "
                  "Saving will replace its changes with yours.")),
        )
        dialog.add_response("cancel", _("Cancel"))
        dialog.add_response("reload", _("Reload"))
        dialog.add_response("save",   _("Save anyway"))
        dialog.set_response_appearance("save", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")

        def _on_response(_dlg, response):
            if response == "save":
                self.write_document(on_done=on_done, overwrite=True)
            elif response == "reload":
                self.reload_from_disk()

        dialog.connect("response", _on_response)
        dialog.present(self._win)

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
            win.show_error(_("Cannot write to '{parent}' — permission denied.").format(parent=path.parent))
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
            for problem in bundle.copy_deck_files(
                    win.editor.get_text(), self.file_path.parent, path.parent):
                log.warning("%s", problem)

        old_pres_temp = self.pres_temp_dir
        self.pres_path     = None
        self.pres_temp_dir = None
        self.file_path     = path
        self.output_path   = path.with_suffix(".pdf")
        win.editor.set_base_path(path)
        if was_draft:
            self._adopt_draft_pictures()
        self.save(on_done=on_done)
        if old_pres_temp and old_pres_temp.exists():
            shutil.rmtree(old_pres_temp, ignore_errors=True)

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
        Unpack a .pres bundle into a temporary folder and open its slides.md.

        The bundle is checked first (see slides/archive.py), so a file that
        would unpack to something enormous is refused rather than allowed to
        fill the disk.  If the deck brought a theme that is not installed
        here, the writer is offered the chance to install it
        (*offer_theme*); until then the deck uses its own copy.
        """
        win = self._win
        self.cleanup_pres_temp()
        try:
            # Use shared /tmp in Flatpak so the generated PDF is accessible to
            # external viewers via the OpenURI portal (Flatpak's $TMPDIR is private).
            tmp_base = "/tmp" if os.environ.get("FLATPAK_ID") else None
            tmp_dir = Path(tempfile.mkdtemp(prefix="presence-", dir=tmp_base))
        except OSError as e:
            win.show_error(_("Could not create temp directory: {error}").format(error=e))
            return
        self.pres_temp_dir = tmp_dir
        try:
            with zipfile.ZipFile(pres_path, "r") as zf:
                safe_extract(zf, tmp_dir, max_bytes=PRES_MAX_BYTES,
                             max_entries=PRES_MAX_ENTRIES)
        except (zipfile.BadZipFile, ArchiveRefused, OSError) as e:
            win.show_error(_("Could not open '{name}': {error}").format(name=pres_path.name, error=e))
            self.cleanup_pres_temp()
            return
        md_path = tmp_dir / "slides.md"
        if not md_path.exists():
            win.show_error(_("Invalid .pres file: 'slides.md' not found inside."))
            self.cleanup_pres_temp()
            return
        self.pres_path = pres_path
        self.load_into_editor(md_path)
        if offer_theme:
            self._offer_carried_theme(tmp_dir)

    def _offer_carried_theme(self, folder: Path) -> None:
        """
        Offer to install the theme a bundle brought, if it is not installed.

        Nothing has to happen for the deck to look right: it renders in its
        own copy either way (see theme_loader.with_deck_theme).  Installing
        only makes the theme available to other decks, so this is a toast
        with a button rather than a question the writer must answer.
        """
        carried = deck_theme(folder)
        if carried is None or carried.slug in load_all_themes():
            return
        self._win.show_toast(
            _("This deck uses its own theme, “{name}”").format(name=carried.name), timeout=10,
            button=_("Install"),
            on_button=lambda: self._install_carried_theme(folder))

    def _install_carried_theme(self, folder: Path) -> None:
        win = self._win
        try:
            theme = install_theme(folder / bundle.DECK_THEME_DIR)
        except ThemeExistsError as e:
            win.show_toast(str(e))
            return
        except (ValueError, OSError) as e:
            win.show_error(_("Could not install the theme: {error}").format(error=e))
            return
        win.refresh_themes()
        win.show_toast(_("Theme “{name}” installed").format(name=theme.name))

    def _in_bundle(self, path: Path) -> bool:
        """True when *path* is inside the unpacked bundle's working folder."""
        if not self.pres_temp_dir:
            return False
        try:
            return path.resolve().is_relative_to(self.pres_temp_dir.resolve())
        except (OSError, RuntimeError):
            return False

    def pack_pres(self, overwrite: bool = False) -> None:
        """
        Re-pack the working folder into the .pres file.

        Every file in the folder goes back in (see slides/bundle.pack), so a
        logo at the top, pictures in subfolders of assets/ and the deck's
        own theme all survive a save.  The zip is written beside the bundle
        and then moved over it, so a failed write never leaves half a file.

        A build re-packs the bundle to carry its new PDF.  If another program
        has changed the bundle since, that is left alone: only a save, which
        has already asked, may write over it (*overwrite*).
        """
        if not self.pres_path or not self.file_path:
            return
        # Only the bundle's own working folder is ever packed.  Any other
        # folder is somewhere the writer keeps other files, and packing it
        # would put all of them in the bundle, in place of the deck.
        if not self._in_bundle(self.file_path):
            log.warning("Not re-packing %s: %s is not inside its working folder",
                        self.pres_path.name, self.file_path)
            return
        if not overwrite and self.changed_on_disk() \
                and self._stamp_of(self.pres_path) is not None:
            return
        tmp = self.pres_path.with_suffix(".pres~")
        try:
            bundle.pack(tmp, self.file_path.parent, self.file_path)
            tmp.replace(self.pres_path)
            # A build re-packs the bundle too; that is this window's own
            # write, not another program's.
            self._disk_stamp = self._stamp_of(self.pres_path)
        except OSError as e:
            log.warning("Could not write .pres bundle: %s", e)
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass

    def cleanup_pres_temp(self) -> None:
        """Remove the pres temp dir and clear pres state."""
        self.discard_pres_temp()
        self.pres_path = None

    def discard_pres_temp(self) -> None:
        """Remove the unpacked bundle, keeping the path it came from."""
        if self.pres_temp_dir and self.pres_temp_dir.exists():
            shutil.rmtree(self.pres_temp_dir, ignore_errors=True)
        self.pres_temp_dir = None

    def setup_pres_save(self, pres_path: Path, on_done=None) -> None:
        """
        Start saving the document as a .pres bundle at *pres_path*.

        Makes a new working folder and fills it with what the deck uses:
        everything from the old bundle, or, from a loose .md, assets/ and
        each file the deck points at.
        """
        win = self._win
        old_file_path = self.file_path
        old_pres_temp = self.pres_temp_dir
        was_draft     = old_file_path is None
        try:
            tmp_base = "/tmp" if os.environ.get("FLATPAK_ID") else None
            tmp_dir = Path(tempfile.mkdtemp(prefix="presence-", dir=tmp_base))
        except OSError as e:
            win.show_error(_("Could not create temp directory: {error}").format(error=e))
            return
        if old_file_path and old_pres_temp:
            # Bundle to bundle: the old working folder is the deck's, all of it.
            try:
                shutil.copytree(old_pres_temp, tmp_dir, dirs_exist_ok=True,
                                ignore=shutil.ignore_patterns(bundle.SLIDES_NAME))
            except OSError as e:
                log.warning("Could not copy the bundle's files: %s", e)
        elif old_file_path:
            # A loose .md: take what it points at, wherever in its folder.
            for problem in bundle.copy_deck_files(
                    win.editor.get_text(), old_file_path.parent, tmp_dir):
                log.warning("%s", problem)
        self.pres_temp_dir = tmp_dir
        self.pres_path     = pres_path
        md_path = tmp_dir / "slides.md"
        self.file_path   = md_path
        self.output_path = tmp_dir / "slides.pdf"
        win.editor.set_base_path(md_path)
        if was_draft:
            self._adopt_draft_pictures()
        self.save(on_done=on_done)
        if old_pres_temp and old_pres_temp != tmp_dir and old_pres_temp.exists():
            shutil.rmtree(old_pres_temp, ignore_errors=True)

    # ── Autosave ──────────────────────────────────────────────────────────────

    def autosave(self) -> bool:
        """
        Write a recovery copy of an unsaved document.  Runs on a timer.

        A document that has a path is keyed by it.  One that does not is
        keyed by this controller's own token, because there is nothing else
        to key it by — and because the single shared ``untitled.md`` that
        used to serve every draft was both unreadable (nothing looked for it)
        and self-destroying (the next draft overwrote it).
        """
        win = self._win
        if self.modified and win.editor.get_text():
            try:
                rd = recovery_dir()
                rd.mkdir(parents=True, exist_ok=True)
                display = self.display_path
                rp = (recovery_path_for(display) if display
                      else untitled_recovery_path(self._untitled_token))
                rp.write_text(win.editor.get_text(), encoding="utf-8")
                # Brief toast so users know their work is protected (#29)
                win.show_toast(_("Autosaved"), timeout=2)
            except OSError as e:
                log.warning("Autosave failed: %s", e)
        return GLib.SOURCE_CONTINUE
