"""
shortcuts.py — Keyboard shortcut reference window.

The groups and their shortcuts are in ``ui/shortcuts.blp``.
"""

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from .resources import ui_path


def build_shortcuts_window(parent: Gtk.Window) -> Gtk.ShortcutsWindow:
    """The reference, ready to present over *parent*."""
    builder = Gtk.Builder.new_from_resource(ui_path("shortcuts"))
    win = builder.get_object("shortcuts")
    win.set_transient_for(parent)
    return win
