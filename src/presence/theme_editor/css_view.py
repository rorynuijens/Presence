"""
css_view.py — The text view a theme's custom stylesheet is edited in.

Built here and not in a ``.blp``, because GtkSourceView is optional: without
it this is a plain text view.
"""

from __future__ import annotations

from collections.abc import Callable

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

try:
    gi.require_version("GtkSource", "5")
    from gi.repository import GtkSource
except (ValueError, ImportError):
    GtkSource = None

from ..handlers import connect
from ..i18n import _


def css_view(css: str, on_changed: Callable) -> Gtk.TextView:
    """A view of *css*; *on_changed* is told of every edit after it is filled."""
    if GtkSource is not None:
        lang = GtkSource.LanguageManager.get_default().get_language("css")
        buf  = GtkSource.Buffer()
        if lang:
            buf.set_language(lang)
        buf.set_highlight_syntax(True)
        view = GtkSource.View.new_with_buffer(buf)
        view.set_show_line_numbers(True)
        view.set_tab_width(2)
        view.set_insert_spaces_instead_of_tabs(True)
    else:
        buf = Gtk.TextBuffer()
        view = Gtk.TextView.new_with_buffer(buf)
    buf.set_text(css)
    connect(buf, "changed", on_changed)

    view.set_monospace(True)
    view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    view.set_left_margin(8)
    view.set_right_margin(8)
    view.set_top_margin(8)
    view.set_bottom_margin(8)
    view.update_property([Gtk.AccessibleProperty.LABEL], [_("Custom CSS")])
    return view
