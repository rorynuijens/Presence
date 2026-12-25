"""
web_pictures.py — Who lets a deck load pictures from the web.

A deck asks, with ``remote_images: true``.  It cannot answer: a deck from
somebody else would then tell their server the moment it was opened.  The
person at the computer answers, once for each deck, and is told which sites it
is about.

The answer is for those sites.  One that turns up in the deck later was never
named to anybody, so it is asked about then.  "Load" is remembered with the
file (see session.py); "Don't load" lasts until the deck is opened again,
which is how to change your mind.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Protocol

from .document_questions import ask_web_pictures
from .session import load_allowed_sites, save_allowed_sites

if TYPE_CHECKING:
    from gi.repository import Adw

    from .converter import Converter
    from .document_controller import DocumentController
    from .settle_clock import SettleClock


class WebHost(Protocol):
    """What this class needs from the window it belongs to, a Gtk.Window."""

    clock:     SettleClock
    converter: Converter


class WebPictures:
    """The sites this window's document may load from."""

    def __init__(self, window: WebHost, documents: DocumentController) -> None:
        self._win = window
        self._docs = documents
        self._refused: frozenset[str] = frozenset()
        # The question on screen, and what goes on once it is answered.
        self._question: Adw.AlertDialog | None = None
        self._then: Callable[[], None] | None = None

    def document_opened(self) -> None:
        """Another document is in the window: start from its own answer."""
        question, self._question, self._then = self._question, None, None
        if question is not None:
            question.force_close()      # it was about the other one
        self._refused = frozenset()
        path = self._docs.display_path
        self._win.converter.allowed_sites = (
            load_allowed_sites(path) if path else frozenset())

    def document_moved(self) -> None:
        """The document has another name now, and its answer goes with it."""
        self._remember()

    def ask_first(self, text: str, then: Callable[[], None]) -> bool:
        """
        Ask about the sites *text* wants to load from, if nobody has answered.

        Returns whether there is a question to wait for.  *then* runs once it
        is answered, whatever the answer.
        """
        if self._question is not None:
            self._then = then
            return True
        win = self._win
        known = win.converter.allowed_sites | self._refused
        sites = [site for site in
                 win.converter.sites_asked_for(text, self._docs.base_dir)
                 if site not in known]
        if not sites:
            return False
        self._then = then
        self._question = ask_web_pictures(
            win, self._docs.display_name, sites,
            lambda allowed: self._answer(question, frozenset(sites), allowed))
        question = self._question
        return True

    def _answer(self, question: Adw.AlertDialog, sites: frozenset[str],
                allowed: bool) -> None:
        if question is not self._question:
            return                      # the document it was about is gone
        then, self._question, self._then = self._then, None, None
        if allowed:
            self._win.converter.allowed_sites |= sites
            self._remember()
            self._win.clock.refresh()
        else:
            self._refused |= sites
        if then is not None:
            then()

    def _remember(self) -> None:
        path = self._docs.display_path
        sites = self._win.converter.allowed_sites
        if path is not None and sites:
            save_allowed_sites(path, sites)
