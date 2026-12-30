"""
open_controller.py — The ways a document arrives in a window.

A new deck from a starter, a file from the chooser, one of the files opened
last, and a draft the app closed on before it was ever saved.  Reading the
file is ``document_controller``'s; this is what asks for it.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from gi.repository import Gio, GLib

from .app_utils import make_file_filter
from .file_dialogs import ask_for_file
from .handlers import connect
from .i18n import _
from .session import (load_recent_files, prune_logos, prune_recovery_files,
                      prune_rehearsals)
from .slides import guide
from .slides.starters import DEFAULT as DEFAULT_STARTER, STARTERS, starter
from .welcome import folder_label

if TYPE_CHECKING:                       # imported for the annotations only
    from .build_coordinator import BuildCoordinator
    from .document_controller import DocumentController
    from .editor import Editor
    from .settle_clock import SettleClock

log = logging.getLogger(__name__)

#: How many of the files opened last the menu lists.
_MAX_RECENT = 8


def menu_labels(paths: list[Path]) -> list[str]:
    """
    What the menu calls each of *paths*.

    That is its name.  Files with the same one also get their folder: as many
    of its last parts as it takes to tell them apart.
    """
    def label(path: Path) -> str:
        twins = [folder_label(p).split("/") for p in paths if p.name == path.name]
        if len(twins) == 1:
            return path.name
        own = folder_label(path).split("/")
        parts = next((n for n in range(1, len(own))
                      if [t[-n:] for t in twins].count(own[-n:]) == 1), len(own))
        return f"{path.name} — {'/'.join(own[-parts:]) or '/'}"

    # In a menu an underscore marks a shortcut key, and two are one.
    return [label(path).replace("_", "__") for path in paths]


class OpenHost(Protocol):
    """
    What this class needs from the window it belongs to.

    Also a Gtk.Window: the file chooser is parented on it.
    """

    editor:    Editor
    documents: DocumentController
    clock:     SettleClock
    builds:    BuildCoordinator

    def add_action(self, action: Gio.Action) -> None: ...
    def remove_action(self, name: str) -> None: ...
    def open_file(self, path: Path) -> None: ...
    def new_window(self) -> OpenHost: ...
    def is_showing_welcome(self) -> bool: ...
    def set_document_title(self, name: str) -> None: ...
    def show_error(self, message: str) -> None: ...


class OpenController:
    """Everything that puts a document in this window, or in a new one."""

    # A draft that was never given a name is offered back once per launch,
    # and the recovery directory is swept once per launch.  Per class, not
    # per window, so File > New does not ask again.
    _untitled_recovery_done: bool = False
    _recovery_swept: bool = False

    def __init__(self, window: OpenHost) -> None:
        self._win = window
        self._recent_menu: Gio.Menu | None = None
        self._recovery_source: int | None = None

    def attach_menus(self, starters: Gio.Menu, recent: Gio.Menu) -> None:
        """Fill the two submenus whose entries are not known in advance."""
        for st in STARTERS:
            starters.append(st.label, f"win.new-from::{st.key}")
        self._recent_menu = recent
        self.refresh_recent()

    def refresh_recent(self) -> None:
        """
        List the files opened last in the menu, and give each its action.

        load_recent_files() has already left out every file that is gone, so
        each entry is one that opens.
        """
        win = self._win
        self._recent_menu.remove_all()
        for i in range(_MAX_RECENT):
            win.remove_action(f"open-recent-{i}")
        paths = [Path(name) for name in load_recent_files()[:_MAX_RECENT]]
        for i, (path, label) in enumerate(zip(paths, menu_labels(paths))):
            self._recent_menu.append(label, f"win.open-recent-{i}")
            action = Gio.SimpleAction.new(f"open-recent-{i}", None)
            connect(action, "activate", self._open_recent, path)
            win.add_action(action)

    def _open_recent(self, _action, _param, path: Path) -> None:
        self._win.documents.check_unsaved(lambda: self._win.open_file(path))

    # ── A new deck ────────────────────────────────────────────────────────────

    def new(self, *_args) -> None:
        self._open_starter(DEFAULT_STARTER.key)

    def new_from(self, _action, param: GLib.Variant) -> None:
        self._open_starter(param.get_string())

    def _open_starter(self, key: str) -> None:
        """
        Open a new window holding the starter deck called *key*.

        Nothing is asked about this window's document first.  It stays open,
        just as it is, so there is nothing to save or lose.
        """
        self._open_unsaved(starter(key).text)

    def _open_unsaved(self, text: str) -> OpenHost:
        """Open a new window holding *text*, a deck without a file."""
        win = self._win.new_window()
        win.editor.set_text(text)
        # After present(), so the strip has an allocation to scale into.
        win.clock.document_replaced(text)
        return win

    def start_here(self) -> None:
        """Start new, from the welcome page: the starter deck, in this window."""
        self._start_here(starter(DEFAULT_STARTER.key).text)

    def _start_here(self, text: str) -> None:
        """Put *text*, a deck without a file, where the welcome page is."""
        self._win.editor.set_text(text)
        self._win.set_document_title(self._win.documents.display_name)
        self._win.clock.document_replaced(text, slide=0)

    def guide(self, *_args) -> None:
        """
        Open the guide: here from the welcome page, else in a new window.

        It is an unsaved deck like any other, so the reader can try things in
        it, and saving it asks where.
        """
        try:
            text = guide.text()
        except OSError as e:
            self._win.show_error(
                _("Could not open the guide: {error}").format(error=e))
            return
        if self._win.is_showing_welcome():
            self._start_here(text)
            win = self._win
        else:
            win = self._open_unsaved(text)
        # A new deck is built when it is asked for, but this one begins by
        # sending the reader to the slides in the strip.
        win.builds.trigger()

    # ── A file ────────────────────────────────────────────────────────────────

    def ask(self, *_args) -> None:
        self._win.documents.check_unsaved(self.show_chooser)

    def show_chooser(self) -> None:
        ask_for_file(
            self._win, _("Open file"),
            [make_file_filter(_("Presence files"), "*.pres", "*.md"),
             make_file_filter(_("Presence bundle"), "*.pres"),
             make_file_filter(_("Markdown files"), "*.md")],
            self._win.open_file)

    # ── A draft that was never saved ──────────────────────────────────────────
    #
    # A file's newer autosave is offered back when that file is opened.  A
    # draft that was never saved has no file to be opened by, so it is
    # offered here, once per launch.

    def start_recovery(self) -> None:
        """
        Look for a draft to offer back, once the window is up.

        On idle, so application.py has finished deciding what this window
        holds, and so the window is mapped first: a dialog presented before
        that can end up unparented on Wayland.
        """
        self._recovery_source = GLib.idle_add(self._check_untitled_recovery)

    def stop(self) -> None:
        """The window is closing: ask nothing more."""
        if self._recovery_source is not None:
            GLib.source_remove(self._recovery_source)
            self._recovery_source = None

    def _sweep_recovery_once(self) -> None:
        """Drop what Presence kept and nobody needs, once per launch."""
        if OpenController._recovery_swept:
            return
        OpenController._recovery_swept = True
        for what, prune in (("abandoned recovery file", prune_recovery_files),
                            ("old logo", prune_logos),
                            ("rehearsal of a deck that is gone", prune_rehearsals)):
            if removed := prune():
                log.info("Removed %d × %s", len(removed), what)

    def _check_untitled_recovery(self) -> bool:
        """Offer back a draft that was never given a name — once, at launch."""
        self._recovery_source = None
        self._sweep_recovery_once()
        if OpenController._untitled_recovery_done:
            return GLib.SOURCE_REMOVE       # another window asked already
        OpenController._untitled_recovery_done = True
        self._offer_untitled_draft()
        return GLib.SOURCE_REMOVE

    def _offer_untitled_draft(self) -> None:
        """Ask about the newest abandoned draft, if there is one."""
        draft = self._win.documents.recovery.pending_draft()
        if draft is not None:
            self._win.documents.recovery.ask_restore(draft)
