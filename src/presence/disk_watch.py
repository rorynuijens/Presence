"""
disk_watch.py — Noticing that another program changed the document.

A deck written in Markdown is often edited outside Presence too: in a git
checkout, or in another editor.  This remembers what the file looked like
when this window last read or wrote it, watches it, and holds the banner
that reports a change.  What to do about one is :mod:`document_controller`'s.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib

log = logging.getLogger(__name__)


#: A file's modified time and size.
Stamp = tuple[int, int]


def stamp_of(path: Path | None) -> Stamp | None:
    """(modified time, size) for *path*, or None if it is not there."""
    if path is None:
        return None
    try:
        st = path.stat()
    except OSError:
        return None
    return st.st_mtime_ns, st.st_size


class DiskWatch:
    """Knows whether the file *path_of()* names is as this window left it."""

    def __init__(self, path_of: Callable[[], Path | None],
                 on_change: Callable[[], None]) -> None:
        self._path_of   = path_of
        self._on_change = on_change
        # The file as this window last read or wrote it, as (modified time,
        # size).  A different answer later means another program — git,
        # another editor — has changed it.
        self._stamp:   Stamp | None           = None
        self._monitor: Gio.FileMonitor | None = None
        self._watched: Path | None            = None
        self._settle_source: int | None       = None
        self._banner = None

    # ── What the file was ─────────────────────────────────────────────────────

    def changed(self) -> bool:
        """True when the file is not what this window last read or wrote."""
        return self._stamp is not None and stamp_of(self._path_of()) != self._stamp

    def exists(self) -> bool:
        return stamp_of(self._path_of()) is not None

    def note_write(self, stamp: Stamp | None = None) -> None:
        """
        The file as it is now is this window's own doing.

        A file written a moment ago, on a thread, is noted by the *stamp* it
        had then, so that a change since still counts as somebody else's.
        """
        self._stamp = stamp or stamp_of(self._path_of())

    def remember(self, stamp: Stamp | None = None) -> None:
        """Note the file as it is now, and watch it from here on."""
        self.note_write(stamp)
        self.clear_banner()
        path = self._path_of()
        if path != self._watched:
            self._watch(path)

    # ── Watching it ───────────────────────────────────────────────────────────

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

    def _on_monitor_changed(self, *_args) -> None:
        # One save in another program is often several events in a row
        # (write, then rename, then attribute change).  Wait for them to
        # stop before looking.
        if self._settle_source is not None:
            GLib.source_remove(self._settle_source)
        self._settle_source = GLib.timeout_add(300, self._on_settled)

    def _on_settled(self) -> bool:
        self._settle_source = None
        self._on_change()
        return GLib.SOURCE_REMOVE

    def stop(self) -> None:
        """Release what outlives a closed window."""
        if self._settle_source is not None:
            GLib.source_remove(self._settle_source)
            self._settle_source = None
        self._unwatch()

    # ── Saying so ─────────────────────────────────────────────────────────────

    def attach_banner(self, banner, on_button: Callable[[], None]) -> None:
        """Take the banner that reports outside changes, and its one button."""
        self._banner = banner
        banner.connect("button-clicked", lambda _banner: on_button())

    def show_banner(self, title: str, button: str) -> None:
        if self._banner is not None:
            self._banner.set_title(title)
            self._banner.set_button_label(button)
            self._banner.set_revealed(True)

    def clear_banner(self) -> None:
        if self._banner is not None:
            self._banner.set_revealed(False)
