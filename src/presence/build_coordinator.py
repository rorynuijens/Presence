"""
build_coordinator.py — When the PDF gets made, and who is waiting for it.

Saving writes the Markdown; building makes the deck.  They are separate in
both directions — a save builds only if the writer asked for that in
Settings, and a build never saves — and this module owns the second one:
what starts a build, what the header chip says about it, and what runs once
it lands.

Four things live here:

*  **The build's state.**  ``built_text``, ``building_text``, ``converting``,
   ``slide_info``, ``thumbnails``, ``problems``, ``html_uri`` and ``built_pdf`` are all
   owned here.  The window asks (``self.builds.html_uri``); nothing writes
   these but this class.  They are about the document that is open: a build
   of the one before it is ignored when it lands.
*  **Whether the build still matches the document.**  Compared by text rather
   than by a modified flag, so undoing back to the built state correctly reads
   as up to date again.  The same words can still make another deck, so the
   pictures, theme, logo and stylesheet they were built with are compared too.
*  **The deferral.**  Everything that consumes the output — Present, the
   exports made from a build, Open PDF — goes through ``with_current_build``,
   so nothing can quietly ship the previous version of the deck.
*  **Fold lines.**  Two sources say where a slide runs out of room and they
   agree, because both come from the same WeasyPrint layout: a build measures
   every slide at once, the live render measures the slide being edited on
   every keystroke.  That one is always the fresher for the slide it
   covers, so its answer wins for that one slide and the build's holds for the
   rest.

The header chip is the window's widget — it sits in the header bar and the
window packs it — but everything it says comes from here, so the window hands
its parts over once with :meth:`attach_chip` rather than being read for them.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from .accelerators import with_key
from .build_file import is_build
from .handlers import Delayed, Weakly
from .i18n import _
from .model import parse_deck

if TYPE_CHECKING:                       # imported for the annotations only
    from .converter import Converter
    from .document_controller import DocumentController
    from .editor import Editor
    from .prefs import PresentationPrefs
    from .problem_list import MessageBanner
    from .sidebar import Sidebar
    from .slides.diagnostics import Problem

log = logging.getLogger(__name__)

#: How long a build is just "Building…".  After that the chip says what it is
#: busy with, and looks again this often.
_LONG_MS = 3000
_AGAIN_MS = 500


class BuildHost(Protocol):
    """
    What this class needs from the window it belongs to.

    Written down so it can be checked, and so it cannot quietly grow: an
    untyped ``window`` lets a controller reach for anything on it, one
    reasonable attribute at a time.  Also a Gtk.Window, since dialogs are
    parented on it.
    """

    editor:         Editor
    sidebar:        Sidebar
    converter:      Converter
    documents:      DocumentController
    messages:       MessageBanner
    present_button: Gtk.Button
    prefs:          PresentationPrefs

    def show_toast(self, message: str, timeout: int = ...) -> None: ...


@dataclass(frozen=True, eq=False)
class _Asked:
    """One build this window asked for.  No two are equal."""
    document: object                    # stands for the document it is of
    text:     str
    settings: tuple                     # the converter's, at that moment


class BuildCoordinator:
    """Owns build state, the header chip and fold lines for :class:`MainWindow`."""

    def __init__(self, window: BuildHost) -> None:
        self._win = window

        # ── The build ────────────────────────────────────────────────────────
        # The document as of the last build that landed, and as of the one
        # running now.  The chip compares text rather than tracking a flag.
        self.built_text:    str | None = None
        self.building_text: str | None = None
        self.converting:    bool       = False
        # What the last build produced, for everything made out of it.
        self.slide_info: list = []
        self.thumbnails: list = []
        self.problems:   list[Problem] = []
        self.html_uri:   str  = ""
        # The PDF it wrote: beside the deck, or in the cache (build_file.py).
        self.built_pdf:  Path | None = None
        # Stands for the document that is open.
        self._document = object()
        # The build that is running, and the newest that has not ended yet.
        # Asking for one while another runs makes these two different.
        self._running: _Asked | None = None
        self._asked:   _Asked | None = None
        # Whether the writer has been told that builds leave a PDF alone.
        self._told_left_alone = False
        # What runs once the build now being asked for lands, in the order it
        # was asked: an export and Present can wait for the same one.
        self._after_build: list = []

        self._fold_lines: list = []
        # Busy indicators taken by whoever is waiting on the running build,
        # released together when it lands or fails.
        self._waiting: list = []
        # The header chip's parts, handed over by the window once built.
        self._chip = self._visual = self._icon = self._spinner = self._label = None
        # Runs while a build is taking long, and before that until it does.
        self._long  = Delayed(_LONG_MS, Weakly(self._say_what_is_slow))
        self._again = Delayed(_AGAIN_MS, Weakly(self._say_what_is_slow))

    # ── Starting a build ──────────────────────────────────────────────────────

    def trigger(self, *_) -> None:
        """
        Build the document as it is on screen right now.

        A build never saves.  It hands the editor's text to the converter,
        so Present, Ctrl+Return and the exports all show what the writer
        sees, without writing anything to disk they did not ask for.
        """
        win  = self._win
        docs = win.documents
        # A deck that wants pictures from the web waits for an answer, so that
        # whatever is made of this build has the pictures it is going to have.
        if docs.web.ask_first(win.editor.get_text(), self.trigger):
            return
        # An unsaved draft has no folder, so its PDF goes to the cache, and
        # base_dir is None, which tells the converter this is a draft (see
        # sources.py).  In a bundle's working folder the PDF is always ours.
        text = win.editor.get_text()
        self._asked = _Asked(self._document, text, win.converter.settings)
        win.converter.convert(
            text, docs.base_dir, self._pdf_beside_deck(),
            asked_for=self._asked, replace=docs.pres_path is not None)

    def chip_clicked(self, *_) -> None:
        """The chip builds, and while a build runs it stops that."""
        if self.converting:
            self._win.converter.stop()
        else:
            self.trigger()

    def build_if_needed(self) -> None:
        """
        Build, unless the last build still holds or the one that is on its
        way is of this very deck.
        """
        asked = self._asked
        if asked is not None and (asked.text, asked.settings) == (
                self._win.editor.get_text(), self._win.converter.settings):
            return
        if not self._has_current_build():
            self.trigger()

    def _has_current_build(self) -> bool:
        """
        Whether there is a build, and it matches the document.

        An export may have been written over the built PDF, or the writer may
        have deleted it, so that is looked at too.
        """
        return (self.state() == "current" and bool(self.html_uri)
                and is_build(self.built_pdf))

    def _pdf_beside_deck(self) -> Path | None:
        """Where the build's PDF goes if nothing else is there."""
        path = self._win.documents.file_path
        return path.with_suffix(".pdf") if path else None

    def document_opened(self) -> None:
        """
        Another document is in the window: nothing built so far is of it.

        What was waiting for a build wanted the document before, so it is let
        go.  A build of that one is stopped.  It may have finished just now;
        :meth:`on_complete` knows it by its ``_Asked``.
        """
        if self.converting:
            self._win.converter.stop()
        self._document = object()
        self._told_left_alone = False
        self._asked = None
        self.built_text = self.built_pdf = None
        self.html_uri = ""
        self.slide_info, self.thumbnails, self.problems = [], [], []
        self._after_build = []
        self.set_build_folds([])
        self._settle_waits()
        self.update_chip()

    def with_current_build(self, action, on_wait=None) -> None:
        """
        Run *action* against a build that matches the document.

        Anything consuming the PDF or HTML goes through here, so no export
        or presentation can quietly ship the previous version of the deck.

        *on_wait* is the busy indicator of the control that asked — the
        Present or Export button — called with True when the action has to
        wait for a build and with False once that build settles, either way.
        A deck that is already current never waits, so it is never called.
        """
        if self._has_current_build():
            action()
            return
        self._after_build.append(action)
        if on_wait is not None:
            self.wait_for_build(on_wait)
        self.build_if_needed()

    def wait_for_build(self, on_wait) -> None:
        """Hold *on_wait* busy until the running build lands or fails."""
        self._waiting.append(on_wait)
        on_wait(True)

    def _settle_waits(self) -> None:
        """Release every indicator waiting on the build that just resolved."""
        waiting, self._waiting = self._waiting, []
        for on_wait in waiting:
            on_wait(False)

    # ── What the chip says ────────────────────────────────────────────────────

    def attach_chip(self, chip, visual, icon, spinner, label) -> None:
        """Take the header chip's parts from the window that built them."""
        self._chip    = chip
        self._visual  = visual
        self._icon    = icon
        self._spinner = spinner
        self._label   = label

    def state(self) -> str:
        """One of 'building', 'stale' or 'current'."""
        if self.converting:
            return "building"
        if self.built_text is None:
            return "stale"
        win = self._win
        # The files last: they are only worth a look if the words are the same.
        if (win.editor.get_text() == self.built_text
                and win.converter.built_from_what_is_there(win.documents.base_dir)):
            return "current"
        return "stale"

    def update_chip(self) -> None:
        """Reflect the build state; safe to call as often as convenient."""
        if self._chip is None:
            return                      # the header bar is not built yet
        state = self.state()

        if state == "building":
            if self._again.waiting:
                return                  # it says more than this already
            self._visual.set_visible_child_name("spinner")
            self._spinner.start()
            self._label.set_label(_("Building…"))
            self._label.add_css_class("dim-label")
            self._chip.set_tooltip_text(_("Stop building"))
        else:
            self._spinner.stop()
            self._visual.set_visible_child_name("icon")
            self._chip.set_tooltip_text(with_key(_("Rebuild now"), "win.convert"))
            if state == "current":
                self._icon.set_from_icon_name("object-select-symbolic")
                self._label.set_label(_("Up to date"))
                self._label.add_css_class("dim-label")
            else:
                self._icon.set_from_icon_name("view-refresh-symbolic")
                self._label.set_label(_("Rebuild needed"))
                self._label.remove_css_class("dim-label")

        # Translators: the chip's state ("Up to date"), then what clicking does.
        state_said = self._label.get_label()
        self._chip.update_property(
            [Gtk.AccessibleProperty.LABEL],
            [_("{state} — stop").format(state=state_said) if state == "building"
             else _("{state} — rebuild").format(state=state_said)])

    def _say_what_is_slow(self) -> None:
        """
        Name what a long build is busy with, and show that it can be stopped.

        Only for a long one: the usual build is over before it could be read.
        """
        if self._chip is None or not self.converting:
            return
        kind, which = self._win.converter.busy_with or ("", 0)
        if kind == "web":
            said = _("Waiting for {site}…").format(site=which)
        elif kind == "slide":
            said = _("Drawing slide {number}…").format(number=which + 1)
        else:
            said = _("Building…")
        if said != self._label.get_label() or self._spinner.get_spinning():
            self._spinner.stop()
            self._icon.set_from_icon_name("media-playback-stop-symbolic")
            self._visual.set_visible_child_name("icon")
            self._label.set_label(said)
            # In a narrow window the chip is only its icon.
            self._chip.set_tooltip_text(said + "\n" + _("Stop building"))
            self._chip.update_property(
                [Gtk.AccessibleProperty.LABEL],
                [_("{state} — stop").format(state=said)])
        self._again.start()

    # ── Converter signals ─────────────────────────────────────────────────────

    def on_started(self, converter) -> None:
        win = self._win
        self.converting = True
        self._long.start()
        # What this build contains; on success it becomes the baseline the
        # chip compares against.  Asked of the converter, not the editor: a
        # build that waited behind another starts from the text it was
        # asked for, and the writer may have typed on since.
        self.building_text = converter.building_text
        self._running = converter.building_for
        win.present_button.set_sensitive(False)
        win.messages.hide()
        self.update_chip()
        # Show per-thumbnail spinners so users know thumbnails are updating
        win.sidebar.set_converting(True)

    def _build_ended(self) -> bool:
        """
        The running build has ended.  True when a newer one was asked for.

        Asking for a build while one runs does not stop the running one; the
        converter queues the new request and starts it as soon as the first
        ends.  Whatever is waiting for the deck has to wait for that one.
        """
        self._quick()
        newer = self._asked is not None and self._asked is not self._running
        if not newer:
            self._asked = None
        self._running = None
        return newer

    def _quick(self) -> None:
        """No build runs, so there is none to say anything about."""
        self._long.cancel()
        self._again.cancel()

    def _was_for_another_document(self) -> bool:
        """
        True, after tidying up, if the build that ended is of another document.

        One was opened while it ran.  Its pictures, its problems and its PDF
        have nothing to do with what is in the window now, which has asked for
        a build of its own.
        """
        if self._running is None or self._running.document is self._document:
            return False
        self._running = None
        self.converting = False
        self._quick()
        self.update_chip()
        self._win.present_button.set_sensitive(True)
        self._win.sidebar.set_converting(False)
        return True

    def on_complete(self, converter, n_slides: int, duration: float,
                    pdf_path: str, html_uri: str) -> None:
        if self._was_for_another_document():
            return
        win = self._win
        self.converting = False
        self.built_text = self.building_text
        # Export or Present asked during this build wants the next one.  It
        # and its busy buttons stay held until that build lands.
        holding = self._build_ended()
        self.update_chip()
        win.present_button.set_sensitive(True)
        self.built_pdf = Path(pdf_path)

        # No toast: a routine build that succeeded is what the chip is for.
        log.debug("Built %d slides in %.2fs", n_slides, duration)
        self.slide_info = converter.slide_info
        self.thumbnails = converter.thumbnails
        self.problems   = converter.problems
        self.html_uri   = html_uri

        # Anything that was waiting for a current build can run now.
        if not holding:
            pending, self._after_build = self._after_build, []
            for action in pending:
                action()

        # Draw the fold rules measured from the page that was just laid out.
        self.set_build_folds(
            [info.get("fold_line") for info in converter.slide_info]
        )

        # Stop thumbnail spinners before replacing content
        win.sidebar.set_converting(False)
        # Shown against the text this build was made from, not the text being
        # typed now, so every picture lands beside the words it was rendered
        # from.  Where the two have drifted apart the live document follows
        # immediately, carrying these pictures onto the slides they still
        # belong to and marking the rest as out of date.
        win.sidebar.update_from_conversion(
            converter.slide_info, converter.thumbnails,
            deck=parse_deck(self.built_text or ""),
            wpm=win.prefs.speaking_rate,
        )
        live_text = win.editor.get_text()
        if live_text != self.built_text:
            win.sidebar.update_from_deck(parse_deck(live_text))

        # A slide that overflowed, a picture that did not resolve and a theme
        # that is not installed all render as a slide that looks deliberate,
        # so the build has to say so.  Composed by the slides layer, which is
        # also what the CLI prints, so both say the same thing about the same
        # deck.
        win.messages.list_problems(self.problems)

        self._say_if_left_alone()
        if win.documents.pres_path:
            win.documents.pack_pres()

        # Last, so that whatever this build re-enabled above cannot leave a
        # button that is still working looking ready.
        if not holding:
            self._settle_waits()

    def _say_if_left_alone(self) -> None:
        """Tell the writer, once a document, why no PDF is beside the deck."""
        beside = self._pdf_beside_deck()
        if (beside is None or beside == self.built_pdf or self._told_left_alone
                or not beside.exists() or is_build(beside)):
            return
        self._told_left_alone = True
        self._win.show_toast(
            _("“{name}” was left as it is, because it may be a PDF you want "
              "to keep").format(name=beside.name), timeout=8)

    def on_stopped(self, _converter) -> None:
        """The writer stopped the build, so there is nothing to tell them."""
        self._ended_without_one()

    def on_failed(self, _converter, message: str) -> None:
        # The converter has already said why, in words (diagnostics.py).
        if self._ended_without_one():
            self._win.messages.say(message)

    def _ended_without_one(self) -> bool:
        """
        Tidy up after a build that made nothing.

        False if it was of a document that is no longer open.
        """
        if self._was_for_another_document():
            return False
        win = self._win
        self.converting = False
        # Leave built_text alone: this build did not change what is on
        # disk, so the chip correctly keeps saying a rebuild is needed.
        self.update_chip()
        win.present_button.set_sensitive(True)
        # Whatever was waiting cannot run against a failed build.  If a newer
        # build is already queued, it waits for that one instead.
        holding = self._build_ended()
        if not holding:
            self._after_build = []
        # Stop thumbnail spinners on failure too
        win.sidebar.set_converting(False)
        if not holding:
            self._settle_waits()
        return True

    # ── Fold lines ────────────────────────────────────────────────────────────

    @property
    def fold_lines(self) -> list:
        return list(self._fold_lines)

    def set_build_folds(self, folds: list) -> None:
        """Replace every fold line from a completed build."""
        self._fold_lines = list(folds)
        self._win.editor.set_fold_lines(self._fold_lines)

    def set_live_fold(self, index: int, fold_line) -> None:
        """Update one slide's fold line from a live render."""
        if index < 0:
            return
        # A slide added since the last build has no slot yet.
        if index >= len(self._fold_lines):
            self._fold_lines.extend([None] * (index + 1 - len(self._fold_lines)))
        elif self._fold_lines[index] == fold_line:
            return                      # nothing moved; skip the redraw
        self._fold_lines[index] = fold_line
        self._win.editor.set_fold_lines(self._fold_lines)
