"""
app/utils.py — Shared GTK/GDK utility helpers for the app package.

All functions here are pure utilities with no side effects on application
state. They exist to eliminate repeated boilerplate across the codebase.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Gdk, GdkPixbuf, Gio, GLib, GObject

from .i18n import _
from .slides.utils import PICTURE_TYPES

log = logging.getLogger(__name__)


class Connections:
    """
    Signal handlers that go when their window does.

    A window whose buttons call it back is in a loop: it holds the button,
    whose handler holds the window.  Python cannot see through GTK's half of
    that, so the window stayed in memory until the app ended.
    """

    def __init__(self) -> None:
        self._made: list[tuple[GObject.Object, int]] = []

    def connect(self, source: GObject.Object, signal: str,
                handler: Callable) -> None:
        self._made.append((source, source.connect(signal, handler)))

    def drop(self) -> None:
        """Disconnect them all.  Safe to call twice."""
        made, self._made = self._made, []
        for source, handler in made:
            source.disconnect(handler)


def png_bytes_to_texture(png: bytes) -> Gdk.Texture | None:
    """
    Decode *png* bytes into a GDK texture ready for use in Gtk.Picture.

    Returns None on any decoding failure rather than raising, so callers
    can simply check the return value and fall back to clearing the picture.
    """
    try:
        return Gdk.Texture.new_from_bytes(GLib.Bytes.new(png))
    except (GLib.Error, TypeError):
        return None


def small_texture(png: bytes, width: int) -> Gdk.Texture | None:
    """*png* no more than *width* wide, for where many are shown at once."""
    loader = GdkPixbuf.PixbufLoader()
    loader.connect("size-prepared", lambda ldr, w, h: ldr.set_size(
        min(w, width), max(1, round(h * min(w, width) / w))))
    try:
        loader.write(png)
        loader.close()
    except GLib.Error:
        return None
    pixbuf = loader.get_pixbuf()
    return Gdk.Texture.new_for_pixbuf(pixbuf) if pixbuf else None


def make_file_filter(name: str, *patterns: str) -> Gtk.FileFilter:
    """
    Build a Gtk.FileFilter with *name* and the given glob *patterns*.

    Example::

        f = make_file_filter("Images", "*.png", "*.jpg", "*.svg")
    """
    f = Gtk.FileFilter()
    f.set_name(name)
    for pat in patterns:
        f.add_pattern(pat)
    return f


def picture_filter() -> Gtk.FileFilter:
    """The files that can be a picture, for a file chooser."""
    f = Gtk.FileFilter()
    f.set_name(_("Pictures"))
    for ext in PICTURE_TYPES:
        f.add_suffix(ext.removeprefix("."))     # whatever its case
    return f


def make_filter_store(*filters: Gtk.FileFilter) -> Gio.ListStore:
    """
    Wrap one or more Gtk.FileFilter objects in a Gio.ListStore as required
    by Gtk.FileDialog.set_filters().

    Example::

        dialog.set_filters(make_filter_store(
            make_file_filter("Markdown", "*.md"),
        ))
    """
    store = Gio.ListStore.new(Gtk.FileFilter)
    for f in filters:
        store.append(f)
    return store


def open_on_desktop(window: Gtk.Window, path: Path,
                    on_error: Callable[[str], None]) -> None:
    """
    Open *path*, a file or a folder, in the app the desktop has for it.

    Gtk.FileLauncher asks the desktop.  Inside Flatpak it goes through the
    OpenURI portal, which hands over the file itself, so a file only the
    sandbox can see opens too.  If no app answers, the folder that holds
    *path* is opened instead, and if that fails *on_error* gets the reason.

    Nothing here runs a program outside the sandbox, so the app needs no
    permission to do that (test_sandbox_escape.py checks it stays so).
    """
    launcher = Gtk.FileLauncher.new(Gio.File.new_for_path(str(path)))

    def _opened(_launcher, result) -> None:
        try:
            launcher.launch_finish(result)
        except GLib.Error as e:
            log.warning("Opening %s failed (%s): %s", path.name, e.domain, e.message)
            launcher.open_containing_folder(window, None, _folder_opened)

    def _folder_opened(_launcher, result) -> None:
        try:
            launcher.open_containing_folder_finish(result)
        except GLib.Error as e:
            on_error(_("Could not open “{name}”: {error}. It is at {path}").format(
                name=path.name, error=e.message, path=path))

    launcher.launch(window, None, _opened)
