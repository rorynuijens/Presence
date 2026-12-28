"""
monitors.py — Which screen the room's window goes on.

**Name the output; never try to move the window.**  Wayland gives a client no
way to position a window, and a bare ``fullscreen()`` passes a NULL output —
"compositor, you choose", which means wherever the window already is.  But
``xdg_toplevel.set_fullscreen`` takes an optional output precisely so a client
can say which screen, and GTK 4 hands a ``GdkMonitor`` straight through to it.
So ``Gtk.Window.fullscreen_on_monitor()`` is the one call that works, on both
backends, and it is the only way the audience screen is ever placed.  Sizing
the window to the target monitor first does not help, because a client can set
its size and not its position, and GNOME Shell does not cycle outputs when a
window is unfullscreened and fullscreened again.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GLib
from ..handlers import connect

if TYPE_CHECKING:                       # imported for the annotations only
    from .slideshow_window import SlideshowWindow

log = logging.getLogger(__name__)


class AudiencePlacement:
    """
    Puts the audience screen on a monitor, and watches the monitors change.

    The target is the monitor the *main window* is not on — read from
    *main_window*, not from the presenter, which is made microseconds before
    the audience screen and has no output association yet, so
    ``get_monitor_at_surface()`` answers None for it.  If the main window
    answers None too, the last monitor in the list is a better guess than the
    first, because the main window is far likelier to be on the first.
    """

    def __init__(self, window: SlideshowWindow, main_window) -> None:
        self._window = window
        self._parent_window = main_window
        self._closing = False
        # Index into the display's monitor list of the output the window is
        # fullscreened on, so the swap button knows what "the other one" is.
        self._monitor_index: int | None = None
        # (monitor, handler id) for each GdkMonitor::invalidate we listen to.
        # The monitors outlive the window, and a handler on one keeps the
        # window alive through its closure, so they are let go on closing.
        self._monitor_handlers: list = []
        # GTK asks for both signals: items-changed on the list for a monitor
        # added or removed, invalidate on each for one going away.
        self._monitors_model = Gdk.Display.get_default().get_monitors()
        self._monitors_handler: int | None = connect(
            self._monitors_model, "items-changed", self._on_monitors_changed)
        for i in range(self._monitors_model.get_n_items()):
            self._watch_monitor(self._monitors_model.get_item(i))
        # From an idle, so the window has a surface before it is placed.
        GLib.idle_add(self._place_on_other_monitor)

    def stop(self) -> None:
        """The window is closing: place it nowhere, and listen to nothing."""
        self._closing = True
        if self._monitors_handler is not None:
            self._monitors_model.disconnect(self._monitors_handler)
            self._monitors_handler = None
        self._unwatch_monitors()

    # ── Watching ──────────────────────────────────────────────────────────────

    def _on_monitors_changed(self, model, pos, removed, added) -> None:
        """
        Called when a monitor is connected or removed (GListModel::items-changed).

        We intentionally do NOT attempt to re-seat the slideshow window here.
        Re-fullscreening a window whose output has just changed underneath it
        races with the compositor's surface teardown — this was the root cause
        of the hotplug crashes (LibreOffice Impress has the same bug, see
        RHBZ #1386948/#1390607).  The window draws a plain texture, so no
        GPU subprocess takes part in that race, but re-seating on hotplug is
        still not worth the risk.

        What we do instead:
          - Connect GdkMonitor::invalidate on any newly added monitors.
            Per GTK lead developer Emmanuele Bassi, BOTH signals are needed:
            items-changed for add/remove, invalidate per-monitor for disconnect.
          - Let the PresenterWindow indicator update separately.
          - Let the user use the swap button to move the window manually.
        """
        if self._closing:
            return
        for i in range(added):
            self._watch_monitor(model.get_item(pos + i))

    def _watch_monitor(self, monitor) -> None:
        """Listen for *monitor* going away, remembering how to stop."""
        if monitor is None:
            return
        try:
            handler = connect(monitor, "invalidate", self._on_monitor_invalidate)
        except Exception:
            return
        self._monitor_handlers.append((monitor, handler))

    def _unwatch_monitors(self) -> None:
        """Let go of every monitor this window listens to."""
        handlers, self._monitor_handlers = self._monitor_handlers, []
        for monitor, handler in handlers:
            try:
                monitor.disconnect(handler)
            except Exception:
                pass            # the monitor is already gone, and took it along

    def _on_monitor_invalidate(self, monitor) -> None:
        """
        Called when a GdkMonitor is about to be removed (GdkMonitor::invalidate).
        Fires before items-changed. We do nothing — just log for diagnostics.
        The user uses the swap button if the remaining monitor needs reseating.
        """
        if self._closing:
            return
        # It is going away and takes its handler with it.
        self._monitor_handlers = [(m, h) for m, h in self._monitor_handlers
                                  if m is not monitor]
        log.debug("Monitor disconnected: %s", monitor.get_connector()
                  if hasattr(monitor, "get_connector") else monitor)

    # ── Placing ───────────────────────────────────────────────────────────────

    def _monitors(self):
        """The display's monitor list, or None if there is no display."""
        display = Gdk.Display.get_default()
        return display.get_monitors() if display is not None else None

    @property
    def n_monitors(self) -> int:
        """How many screens there are now."""
        monitors = self._monitors()
        return monitors.get_n_items() if monitors is not None else 0

    def _monitor_of_main_window(self) -> int | None:
        """
        Index of the monitor holding the main window, or None if it cannot
        be determined.  Read from the main window rather than the presenter
        because the presenter has not been mapped yet.
        """
        if self._parent_window is None:
            return None
        display  = Gdk.Display.get_default()
        monitors = self._monitors()
        if display is None or monitors is None:
            return None
        try:
            surface = self._parent_window.get_surface()
            if surface is None:
                return None
            here = display.get_monitor_at_surface(surface)
        except Exception:
            return None
        if here is None:
            return None
        for i in range(monitors.get_n_items()):
            if monitors.get_item(i) is here:
                return i
        return None

    def _fullscreen_on(self, index: int) -> None:
        """
        Fullscreen the window on the monitor at `index`, naming that
        output to the compositor.  Falls back to an unplaced fullscreen if
        the index has gone stale — a monitor can be unplugged between the
        choice and the call.
        """
        monitors = self._monitors()
        monitor  = monitors.get_item(index) if monitors is not None else None
        if monitor is None:
            self._window.fullscreen()
            return
        try:
            self._window.fullscreen_on_monitor(monitor)
            self._monitor_index = index
        except Exception as e:
            log.debug("fullscreen_on_monitor() raised: %s", e)
            self._window.fullscreen()

    def _place_on_other_monitor(self) -> bool:
        """
        Fullscreen the window on the monitor the main window is not on.
        Called once at startup, from an idle so the surface exists first.
        """
        if self._closing:
            return GLib.SOURCE_REMOVE

        n = self.n_monitors

        if n < 2:
            # One screen — there is no "other" to move to, and covering the
            # one there is hides the presenter.  Open beside it instead.
            self._window.open_beside()
            return GLib.SOURCE_REMOVE

        here = self._monitor_of_main_window()
        if here is None:
            # Unknown: the last monitor is the better guess, because the
            # main window is far likelier to be on the first.
            target = n - 1
        else:
            target = next(i for i in range(n) if i != here)

        self._fullscreen_on(target)
        return GLib.SOURCE_REMOVE

    def move_to_other_monitor(self) -> None:
        """
        Move the slideshow to the next monitor (triggered by swap button).

        Naming the output is the whole mechanism: with more than two screens
        this walks around the list, so pressing the button repeatedly always
        reaches every one of them.
        """
        if self._closing:
            return

        n = self.n_monitors
        if n < 2:
            # Nowhere else to go: the button fills the one screen, or gives
            # it back.
            self._window.toggle_fullscreen()
            return

        current = self._monitor_index
        if current is None:
            # Never placed, or placement fell back to an unnamed output.
            # Start from wherever the main window is not.
            here = self._monitor_of_main_window()
            target = 0 if here is None else next(
                i for i in range(n) if i != here
            )
        else:
            target = (current + 1) % n

        log.debug("Moving slideshow to monitor %d of %d", target, n)
        self._fullscreen_on(target)

    def only_monitor(self) -> Gdk.Monitor | None:
        """The first monitor, for the window to be half the size of."""
        monitors = self._monitors()
        return monitors.get_item(0) if monitors is not None else None
