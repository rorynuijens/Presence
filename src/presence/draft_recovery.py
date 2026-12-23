"""
draft_recovery.py — Autosaving a document, and offering it back.

Autosave is a promise kept for every document.  A file's newer autosave is
offered back whenever the file is opened, from anywhere.  A draft that was
never named has no path to key on, so it autosaves under a token of its own,
and the window offers an abandoned one back once per launch.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import uuid4

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import GLib

from .document_questions import ask_restore_autosave, ask_restore_draft
from .i18n import _
from .session import (delete_untitled_recovery, list_untitled_recoveries,
                      recovery_dir, recovery_path_for, untitled_recovery_path)
from .slides.files import write_file

if TYPE_CHECKING:
    from .document_controller import DocumentController, DocumentHost

log = logging.getLogger(__name__)


class DraftRecovery:
    """The autosaves of one window's document."""

    def __init__(self, window: DocumentHost,
                 documents: DocumentController) -> None:
        self._win = window
        self._documents = documents
        # This draft's own name in the recovery directory, for as long as it
        # has no name of its own on disk, so two windows' drafts never share
        # a file.
        self._token = uuid4().hex[:12]

    @property
    def draft_path(self) -> Path:
        """Where this window's document autosaves while it has no name."""
        return untitled_recovery_path(self._token)

    def forget_draft(self) -> None:
        """Drop the nameless autosave: the window's document has a name now."""
        delete_untitled_recovery(self._token)

    # ── Autosave ──────────────────────────────────────────────────────────────

    def autosave(self) -> bool:
        """
        Write a recovery copy of an unsaved document.  Runs on a timer.

        A document that has a path is keyed by it.  One that does not is
        keyed by this window's own token, because there is nothing else to
        key it by, and two drafts must never share a file.
        """
        win = self._win
        if self._documents.modified and win.editor.get_text():
            try:
                recovery_dir().mkdir(parents=True, exist_ok=True)
                display = self._documents.display_path
                path = recovery_path_for(display) if display else self.draft_path
                write_file(path, win.editor.get_text())
                # A brief toast, so the writer knows the work is safe.
                win.show_toast(_("Autosaved"), timeout=2)
            except OSError as e:
                log.warning("Autosave failed: %s", e)
        return GLib.SOURCE_CONTINUE

    # ── Offering one back ─────────────────────────────────────────────────────

    def check_after_open(self, path: Path) -> bool:
        """Offer an autosave of the document that just opened, if it is newer."""
        if self._documents.display_path != path:
            return GLib.SOURCE_REMOVE          # the open did not land
        recovery = recovery_path_for(path)
        try:
            if recovery.stat().st_mtime <= path.stat().st_mtime:
                return GLib.SOURCE_REMOVE
        except OSError:
            return GLib.SOURCE_REMOVE

        def restore() -> None:
            try:
                self._documents.restore_autosave(
                    recovery.read_text(encoding="utf-8"))
            except OSError as e:
                self._win.show_error(
                    _("Could not read the autosave: {error}").format(error=e))

        ask_restore_autosave(self._win, path.name, restore)
        return GLib.SOURCE_REMOVE

    def pending_draft(self) -> Path | None:
        """
        The newest draft left behind that was never saved anywhere.

        This window's own file is excluded — it is not lost, it is open.
        """
        for draft in list_untitled_recoveries():
            if draft != self.draft_path:
                return draft
        return None

    def ask_restore(self, draft: Path,
                    on_settled: Callable[[], None] | None = None) -> None:
        """
        Offer *draft* back, and let the writer discard it for good.

        *on_settled* runs when the draft was not restored — it is what the
        caller was going to do instead.
        """
        try:
            when = datetime.fromtimestamp(draft.stat().st_mtime)
        except OSError:
            return
        settled = on_settled or (lambda: None)

        def discard() -> None:
            try:
                draft.unlink(missing_ok=True)
            except OSError as e:
                log.warning("Could not discard draft %s: %s", draft, e)
            settled()

        ask_restore_draft(self._win, when, lambda: self.restore(draft),
                          discard, settled)

    def restore(self, draft: Path) -> None:
        """Put *draft* in a window that is free to hold it."""
        win = self._win
        try:
            text = draft.read_text(encoding="utf-8")
        except OSError as e:
            win.show_error(_("Could not read the draft: {error}").format(error=e))
            return
        target = self
        if self._documents.file_path is not None or win.editor.get_text().strip():
            # This window is already holding a document.  The draft is a
            # second one, so it gets a window rather than the writer's file.
            target = win.new_window().documents.recovery
        target.adopt(text, draft)

    def adopt(self, text: str, draft: Path) -> None:
        """Restore an unsaved draft here, and take over autosaving it."""
        mine = self.draft_path
        if draft != mine:
            try:
                draft.replace(mine)
            except OSError as e:
                # Not fatal: the next autosave writes *mine* anyway.  It only
                # means the old file is left to the sweep.
                log.warning("Could not take over draft %s: %s", draft, e)
        self._documents.restore_autosave(text)
