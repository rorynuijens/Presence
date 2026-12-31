"""
talk_controller.py — Presenting and rehearsing the deck.

Opens the presenter on a build that matches the document, keeps what a
rehearsal measured, and shows the talk's timer in the main window while it
runs.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Protocol

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk

from .handlers import connect
from .i18n import _, ngettext
from .memory import release_unused
from .model import Deck
from .presenter import PresenterWindow
from .rehearsals import DeckRehearsals

if TYPE_CHECKING:                       # imported for the annotations only
    from .build_coordinator import BuildCoordinator
    from .busy_indicator import BusyIndicator
    from .document_controller import DocumentController
    from .editor import Editor
    from .prefs import PresentationPrefs
    from .settle_clock import SettleClock
    from .sidebar import Sidebar


class TalkHost(Protocol):
    """
    What this class needs from the window it belongs to.

    Also a Gtk.Window: the presenter is opened over it.
    """

    editor:       Editor
    sidebar:      Sidebar
    documents:    DocumentController
    builds:       BuildCoordinator
    clock:        SettleClock
    prefs:        PresentationPrefs
    present_busy: BusyIndicator

    def get_application(self) -> Gtk.Application: ...
    def set_subtitle(self, text: str) -> None: ...
    def update_word_count(self, deck: Deck) -> None: ...
    def show_error(self, message: str) -> None: ...
    def show_toast(self, message: str, timeout: int = ...,
                   button: str | None = ..., on_button=...) -> None: ...


class TalkController:
    """Opens the presenter, for a talk or for a rehearsal."""

    def __init__(self, window: TalkHost) -> None:
        self._win = window
        # How long each slide took the last time it was rehearsed.
        self._rehearsals = DeckRehearsals()

    def present(self, *_args) -> None:
        """Build if the deck has moved on, then open presenter mode."""
        self._open_when_built(self.open_presenter)

    def rehearse(self, *_args) -> None:
        """Build if the deck has moved on, then rehearse it."""
        self._open_when_built(lambda: self.open_presenter(rehearse=True))

    def _open_when_built(self, open_it: Callable[[], None]) -> None:
        # The button is greyed out while it waits, but its shortcut is not,
        # and one talk is enough.
        if not self._win.present_busy.busy:
            self._win.builds.with_current_build(
                open_it, on_wait=self._win.present_busy)

    def open_presenter(self, *_args, rehearse: bool = False) -> None:
        if not self._win.builds.html_uri or not self._win.builds.slide_info:
            self._win.show_error(_("Convert the presentation first to open presenter mode."))
            return
        # The text the presenter shows: the build's, not whatever has been
        # typed since — the times it measures belong to these slides.
        text = self._win.builds.built_text or self._win.editor.get_text()
        path = self._win.documents.display_path
        presenter = PresenterWindow(
            html_uri=self._win.builds.html_uri,
            pdf_path=self._win.builds.stage_pdf,
            slide_info=self._win.builds.slide_info,
            thumbnails=self._win.builds.thumbnails,
            parent_window=self._win,
            prefs=self._win.prefs,
            rehearse=rehearse,
            rehearsed=self._rehearsals.times_for(path, text),
            on_rehearsed=lambda measured: self.keep_rehearsal(path, text, measured),
            application=self._win.get_application(),
        )
        connect(presenter, "timer-tick", self._on_timer_tick)
        connect(presenter, "close-request", self._on_closed)
        presenter.present()

    def rehearsed_for(self, slides: list) -> list:
        """The strip's question: the rehearsed time of each (key, title)."""
        rehearsal = self._rehearsals.current(self._win.documents.display_path)
        return rehearsal.times_for(slides) if rehearsal else [None] * len(slides)

    def keep_rehearsal(self, path, text: str, measured: list) -> None:
        """File what a rehearsal measured, and offer to take it back."""
        try:
            previous = self._rehearsals.record(path, text, measured)
        except OSError as e:
            self._win.show_error(
                _("Could not save the rehearsal timings: {error}").format(error=e))
            return
        self._win.sidebar.refresh_rehearsal()
        timed = sum(1 for m in measured if m is not None)

        def undo() -> None:
            self._rehearsals.restore(path, previous)
            self._win.sidebar.refresh_rehearsal()

        self._win.show_toast(
            ngettext("Rehearsal timings saved for {count} slide",
                     "Rehearsal timings saved for {count} slides", timed)
            .format(count=timed),
            button=_("Undo"), on_button=undo)

    def _on_timer_tick(self, win, elapsed: int,
                       target: int) -> None:
        """Show the live presenter timer under the title."""
        m, s = divmod(elapsed, 60)
        h, m = divmod(m, 60)
        if h:
            elapsed_str = f"{h:02d}:{m:02d}:{s:02d}"
        else:
            elapsed_str = f"{m:02d}:{s:02d}"
        if target > 0:
            tm, ts = divmod(target, 60)
            # Translators: elapsed time, then the target, "Speaking: 04:10 / 20:00".
            subtitle = _("Speaking: {elapsed} / {target}").format(
                elapsed=elapsed_str, target=f"{tm:02d}:{ts:02d}")
        else:
            subtitle = _("Speaking: {elapsed}").format(elapsed=elapsed_str)
        self._win.set_subtitle(subtitle)

    def _on_closed(self, _presenter) -> bool:
        """Restore subtitle when presenter window closes."""
        self._win.update_word_count(self._win.clock.deck)
        # Once the windows are gone.  Here and not on a thread, because it is
        # widgets that are collected, and GTK wants those on this one.
        GLib.idle_add(release_unused, priority=GLib.PRIORITY_LOW)
        return False   # allow normal close to proceed
