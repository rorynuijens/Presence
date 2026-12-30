"""
source_view.py — The text view the editor is built around.

GtkSourceView where it is installed, a plain text view where it is not.  In
Python rather than Blueprint because of that choice: a template that named
GtkSourceView could not be loaded without it.
"""

from __future__ import annotations

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

try:
    gi.require_version("GtkSource", "5")
    from gi.repository import GtkSource
except (ValueError, ImportError):
    GtkSource = None

from ..i18n import _


def build_view() -> tuple[Gtk.TextView, Gtk.TextBuffer]:
    """A new view for Markdown, and the buffer in it."""
    if GtkSource is None:
        buffer = Gtk.TextBuffer()
        view = Gtk.TextView()
    else:
        buffer = GtkSource.Buffer()
        language = GtkSource.LanguageManager.get_default().get_language("markdown")
        if language:
            buffer.set_language(language)
        buffer.set_highlight_syntax(True)
        buffer.set_highlight_matching_brackets(True)
        view = GtkSource.View()
        view.set_show_line_numbers(True)
        view.set_tab_width(4)
        view.set_insert_spaces_instead_of_tabs(True)
        view.set_auto_indent(True)
        view.set_highlight_current_line(True)
        # A line drawn at a column, which leaves the minimum width alone.
        view.set_show_right_margin(True)
    view.set_buffer(buffer)
    view.set_monospace(True)
    view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    view.set_left_margin(52)
    view.set_right_margin(16)
    view.set_top_margin(12)
    view.set_bottom_margin(12)
    view.update_property([Gtk.AccessibleProperty.LABEL],
                         [_("Text of the presentation")])
    return view, buffer
