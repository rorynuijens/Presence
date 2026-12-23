"""
resources.py — The window's compiled interface files.

Static widget trees are written in Blueprint, in ``ui/*.blp``.
``build-aux/compile-ui.sh`` turns them into one file, ``presence.gresource``,
which sits in this folder wherever Presence is installed: the Flatpak, a
meson or pip install, and a source checkout alike.

A class asks for its interface with :func:`ui_path`, which loads the file the
first time.  ``@Gtk.Template`` needs it while the class is being defined, so
loading it from the application's start-up would only work for as long as
nobody imported a module earlier.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import gi
gi.require_version("Gio", "2.0")
from gi.repository import Gio

from .app_id import RESOURCE_BASE
from .i18n import bind_for_gtk

RESOURCE_FILE = Path(__file__).resolve().parent / "presence.gresource"


@lru_cache(maxsize=1)
def _load() -> None:
    """Register the compiled interface files with GTK, once."""
    if not RESOURCE_FILE.is_file():
        raise FileNotFoundError(
            f"{RESOURCE_FILE} is missing: the interface has not been "
            "compiled. In a source checkout, run build-aux/compile-ui.sh.")
    Gio.resources_register(Gio.Resource.load(str(RESOURCE_FILE)))
    # GTK translates these files itself.
    bind_for_gtk()


def ui_path(name: str) -> str:
    """The resource path of ``ui/<name>.blp``, ready for GTK to read."""
    _load()
    return f"{RESOURCE_BASE}/ui/{name}.ui"
