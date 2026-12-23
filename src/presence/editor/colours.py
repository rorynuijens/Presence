"""
colours.py — The editor's own colours, for the system's light and dark style.
"""

from __future__ import annotations

from pathlib import Path

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

from .source_view import GtkSource

# One scheme per system style, picked in apply_scheme() and re-picked on
# Adw.StyleManager's notify::dark, so a writer in GNOME's dark style gets a
# dark sheet as well as dark chrome.
#
# The chains end in GtkSourceView's own Adwaita pair, which every install has.
# `presence-markdown` is the frozen original: it is still installed,
# still light, and still pins the selection colour to the pre-GNOME-47 blue, so
# it sits behind the file that replaced it rather than in front of it.
SCHEMES_LIGHT = ("presence-markdown-light", "presence-markdown",
                 "Adwaita", "tango", "classic")
SCHEMES_DARK  = ("presence-markdown-dark", "Adwaita-dark",
                 "classic-dark", "solarized-dark")

# Tag colours the buffer sets itself, rather than the scheme: (light, dark).
# Read against the scheme's background above — dimmer than the body text on a
# white sheet means darker, and on a dark one means lighter, so one value
# cannot serve both.
TAG_COLOURS = {
    # The "---" itself, demoted behind the band drawn over it.
    "presence-separator": ("#9a9996", "#8b8a88"),
    # The "+++" that holds the rest of a slide back — the same hand, quieter,
    # because a step is a boundary inside a slide rather than between two.
    "presence-step":      ("#b0aeab", "#7a7977"),
    # ![ ]( ) delimiters, the description, and the path.
    "presence-img-punct": ("#888888", "#8f8f8f"),
    "presence-img-desc":  ("#555577", "#b3b3d4"),
    "presence-img-src":   ("#777777", "#9a9a9a"),
    "presence-img-attrs": ("#7a6a2f", "#c8b86a"),
    # Focus mode's wash over the slides you are not writing.
    "presence-unfocused": ("#b6b6b6", "#5f5f5f"),
}

_schemes_registered = False


def _register_style_schemes() -> None:
    """
    Make the bundled schemes findable however Presence was installed.

    meson drops them in ``datadir/gtksourceview-5/styles``, which is already on
    the manager's search path; a pip install leaves them in the package,
    which is not.  Without the package directory on the path the editor
    there would fall back to plain Adwaita.  The installed copy is found
    first where there is one.
    """
    global _schemes_registered
    if _schemes_registered or GtkSource is None:
        return
    _schemes_registered = True
    mgr = GtkSource.StyleSchemeManager.get_default()
    here = str(Path(__file__).parent.parent)
    if here not in mgr.get_search_path():
        mgr.append_search_path(here)


def is_dark() -> bool:
    """Whether the system is asking for the dark style right now."""
    try:
        return Adw.StyleManager.get_default().get_dark()
    except Exception:
        return False


def tag_colour(name: str) -> str:
    """The colour tag *name* should carry against the current background."""
    light, dark = TAG_COLOURS[name]
    return dark if is_dark() else light


def apply_scheme(buffer: Gtk.TextBuffer) -> None:
    """Give a GtkSource *buffer* the scheme for the system style."""
    _register_style_schemes()
    mgr = GtkSource.StyleSchemeManager.get_default()
    for name in (SCHEMES_DARK if is_dark() else SCHEMES_LIGHT):
        scheme = mgr.get_scheme(name)
        if scheme:
            buffer.set_style_scheme(scheme)
            break


def ensure_tag(buffer: Gtk.TextBuffer, name: str, **properties) -> Gtk.TextTag:
    """The tag *name*, created with *properties* if the buffer has none."""
    return (buffer.get_tag_table().lookup(name)
            or buffer.create_tag(name, **properties))
