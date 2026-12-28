"""
unfinished.py — The exports a window has begun and not finished.

An export writes on a thread, and may first wait for a build.  Closing the
window ends both.  So closing asks :meth:`Unfinished.before_closing`, which
says what is still being written and goes on by itself once that is done.
"""

from __future__ import annotations

from collections.abc import Callable

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk

from .document_questions import ask_close_anyway


class Unfinished:
    """What one window still has to write.  For the main thread only."""

    def __init__(self, window: Gtk.Window) -> None:
        self._win = window
        self._names: list[str] = []
        self._failed = False
        # The question on screen, and what to do once it is answered.
        self._question: Adw.AlertDialog | None = None
        self._close: Callable[[], None] | None = None

    def __bool__(self) -> bool:
        return bool(self._names)

    def begin(self, name: str) -> None:
        """*name* is going to be written."""
        self._names.append(name)

    def end(self, name: str, failed: bool = False) -> None:
        """*name* is written, or is not going to be."""
        self._names.remove(name)
        if failed:
            self.fail()
        # On idle: a build that is done is followed by the export it was for.
        GLib.idle_add(self._look)

    def fail(self) -> None:
        """Something went wrong that the writer has to see: stay open."""
        self._failed = True

    def before_closing(self, close: Callable[[], None]) -> None:
        """
        Call *close* once nothing is being written, or the writer says so.

        It is not called if an export fails meanwhile: the window then stays,
        to say why.
        """
        if not self._names:
            close()
            return
        self._close, self._failed = close, False
        if self._question is None:
            self._question = ask_close_anyway(
                self._win, self._names[0],
                on_close=self._go, on_stay=self._stay)

    def _look(self) -> bool:
        if self._question is not None and not self._names:
            if self._failed:
                self._stay()
            else:
                self._go()
        return GLib.SOURCE_REMOVE

    def _stay(self) -> None:
        question, self._question, self._close = self._question, None, None
        if question is not None:
            question.force_close()

    def _go(self) -> None:
        close = self._close
        self._stay()
        if close is not None:
            close()
