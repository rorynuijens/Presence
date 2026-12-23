"""
busy_indicator.py — A header button that says it is working.
"""

from __future__ import annotations

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk


class BusyIndicator:
    """
    A header button whose icon becomes a spinner while it is working.

    Present and Export can both start work that does not finish on the click:
    a build has to run first, and an image or handout export then rasterizes
    the whole deck.  The button the writer pressed says so itself, rather
    than leaving it to the build chip at the other end of the header.

    Waits are counted rather than flagged, because an export takes one for the
    build and another for the render and the two overlap; the button has to
    stay busy until the last of them lets go.

    *stack* is the button's child, with an "idle" page and a "busy" page
    that holds *spinner*.
    """

    def __init__(self, button: Gtk.Widget, stack: Gtk.Stack,
                 spinner: Gtk.Spinner) -> None:
        self._button  = button
        self._stack   = stack
        self._spinner = spinner
        self._waits   = 0

    @property
    def busy(self) -> bool:
        return self._waits > 0

    def __call__(self, busy: bool) -> None:
        """Take or release one wait — usable directly as an on_wait callback."""
        self._waits = max(0, self._waits + (1 if busy else -1))
        if self._waits:
            self._spinner.start()
            self._stack.set_visible_child_name("busy")
        else:
            self._stack.set_visible_child_name("idle")
            self._spinner.stop()
        self._button.set_sensitive(not self._waits)
