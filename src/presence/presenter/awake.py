"""
awake.py — Keeping the screen on for as long as a talk runs.
"""

from __future__ import annotations

import logging

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from ..i18n import _

log = logging.getLogger(__name__)


class StayAwake:
    """
    Asks the session not to blank or lock, from now until :meth:`stop`.

    A speaker is talking, not typing, and GNOME blanks the screen after five
    minutes of no input: a slide discussed for longer than that would take the
    audience screen down with it.
    """

    def __init__(self, window: Gtk.Window, parent_window) -> None:
        get_app = getattr(parent_window, "get_application", None)
        self._app: Gtk.Application | None = get_app() if callable(get_app) else None
        # What releases it.  0 means the session manager refused or is not
        # there, and there is nothing to release.
        self.cookie = 0
        if self._app is None:
            return
        try:
            self.cookie = self._app.inhibit(
                window, Gtk.ApplicationInhibitFlags.IDLE, _("Presenting a slideshow"))
        except Exception as e:                       # no session manager
            log.debug("could not inhibit idle: %s", e)

    def stop(self) -> None:
        """Let the session blank and lock again.  Safe to call twice."""
        cookie, self.cookie = self.cookie, 0
        if not cookie or self._app is None:
            return
        try:
            self._app.uninhibit(cookie)
        except Exception as e:
            log.debug("could not release idle inhibit: %s", e)
