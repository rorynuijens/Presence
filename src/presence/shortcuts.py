"""
shortcuts.py — The keyboard shortcuts dialog.

The sections and their shortcuts are in ``ui/shortcuts.blp``.
"""

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

from .resources import ui_path


def build_shortcuts_dialog() -> Adw.ShortcutsDialog:
    """The reference, ready to present over a window."""
    builder = Gtk.Builder.new_from_resource(ui_path("shortcuts"))
    return builder.get_object("shortcuts")
