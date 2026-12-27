"""
find_bar.py — Find and replace.
"""

from __future__ import annotations

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GLib, GObject, Gtk

from ..handlers import connect, connect_call
from ..i18n import _, ngettext
from ..resources import ui_path
from .actions import selected_text, selection_bounds
from .source_view import GtkSource


@Gtk.Template(resource_path=ui_path("find-bar"))
class FindBar(Gtk.Box):
    """
    The bar above the text, which finds in the view it is attached to.

    Signals:
        close   the writer is done with it (the close button, or Escape)
    """

    __gtype_name__ = "PresenceFindBar"

    __gsignals__ = {
        "close": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    _search_entry:    Gtk.SearchEntry  = Gtk.Template.Child("search_entry")
    _match_label:     Gtk.Label        = Gtk.Template.Child("match_label")
    _previous_btn:    Gtk.Button       = Gtk.Template.Child("previous_btn")
    _next_btn:        Gtk.Button       = Gtk.Template.Child("next_btn")
    _case_btn:        Gtk.ToggleButton = Gtk.Template.Child("case_btn")
    _regex_btn:       Gtk.ToggleButton = Gtk.Template.Child("regex_btn")
    _close_btn:       Gtk.Button       = Gtk.Template.Child("close_btn")
    _replace_row:     Gtk.Box          = Gtk.Template.Child("replace_row")
    _replace_entry:   Gtk.Entry        = Gtk.Template.Child("replace_entry")
    _replace_btn:     Gtk.Button       = Gtk.Template.Child("replace_btn")
    _replace_all_btn: Gtk.Button       = Gtk.Template.Child("replace_all_btn")

    def __init__(self) -> None:
        super().__init__()
        self._view:   Gtk.TextView | None = None
        self._buffer: Gtk.TextBuffer | None = None
        self._search_settings = None
        self._search_context  = None
        # Around the match that was found last.
        self._match: tuple[Gtk.TextMark, Gtk.TextMark] | None = None
        # What Replace all did, shown until the next search.
        self._notice = ""

    def attach(self, view: Gtk.TextView) -> None:
        """Find in *view*.  Without GtkSourceView the bar finds nothing."""
        self._view   = view
        self._buffer = view.get_buffer()
        if GtkSource is not None:
            self._search_settings = GtkSource.SearchSettings()
            self._search_settings.set_wrap_around(True)
            self._search_context = GtkSource.SearchContext.new(
                self._buffer, self._search_settings)
            self._search_context.set_highlight(True)
            # Counting a long deck takes a moment, and finishes by itself.
            connect(self._search_context, "notify::occurrences-count",
                                         self._update_match_label)
            connect(self._buffer, "notify::cursor-position",
                                 self._update_match_label)
            connect(self._search_entry, "search-changed", self._search)
            connect(self._search_entry, "activate", self._find_next)
            connect(self._previous_btn, "clicked", self._find_prev)
            connect(self._next_btn, "clicked", self._find_next)
            connect(self._case_btn, "toggled", self._search)
            connect(self._regex_btn, "toggled", self._search)
            connect(self._replace_entry, "activate", self._replace_one)
            connect(self._replace_btn, "clicked", self._replace_one)
            connect(self._replace_all_btn, "clicked", self._replace_all)
        connect_call(self._close_btn, "clicked", self.emit, "close")

        keys = Gtk.EventControllerKey()
        connect(keys, "key-pressed", self._on_key)
        self.add_controller(keys)

    def open(self, replace: bool) -> None:
        """Take the keyboard, with the replace row or without it."""
        self._replace_row.set_visible(replace)
        if not replace:
            selected, has_sel = selected_text(self._buffer)
            if has_sel:
                self._search_entry.set_text(selected)
        self._search_entry.grab_focus()
        # Closing the bar ended the search but kept the word.
        self._search()

    def clear(self) -> None:
        """Stop marking matches."""
        if self._search_settings is not None:
            self._search_settings.set_search_text("")

    def _on_key(self, _ctrl, keyval: int, _keycode, _state) -> bool:
        if keyval == Gdk.KEY_Escape:
            self.emit("close")
            return True
        return False

    # ── Finding ───────────────────────────────────────────────────────────────

    def _search(self, *_args) -> None:
        """Look for what the bar says now."""
        if self._search_settings is None:
            return
        self._notice = ""
        self._search_settings.set_search_text(self._search_entry.get_text())
        self._search_settings.set_case_sensitive(self._case_btn.get_active())
        self._search_settings.set_regex_enabled(self._regex_btn.get_active())
        self._update_match_label()

    def _find_next(self, *_args) -> None:
        self._select_match(forward=True)

    def _find_prev(self, *_args) -> None:
        self._select_match(forward=False)

    def _select_match(self, forward: bool) -> None:
        """
        Select the next match, or the previous one, if there is one.

        The search starts past the match that was found last.  Enter can come
        before the entry has reported its new text, so that is read first.
        """
        self._search()
        context = self._search_context
        search = context.forward if forward else context.backward
        before, after = self._selected()
        start = after if forward else before
        found, first, end, _wrapped = search(start)
        if found:
            for mark in self._match or ():
                self._buffer.delete_mark(mark)
            self._match = (self._buffer.create_mark(None, first, True),
                           self._buffer.create_mark(None, end, False))
            self._buffer.select_range(first, end)
            self._view.scroll_to_iter(first, 0.1, True, 0.5, 0.5)
        self._update_match_label()

    def _selected(self) -> tuple[Gtk.TextIter, Gtk.TextIter]:
        """
        The start and end of the selection, or the cursor twice.

        One widget at a time holds the selection, and the entry can take it by
        selecting its own text.  The cursor is then still where the match that
        was found last begins, and that match is the answer.
        """
        bounds = selection_bounds(self._buffer)
        if bounds is not None:
            return bounds
        cursor = self._buffer.get_iter_at_mark(self._buffer.get_insert())
        if self._match is not None:
            start, end = map(self._buffer.get_iter_at_mark, self._match)
            if start.equal(cursor):
                return start, end
        return cursor, cursor.copy()

    def _update_match_label(self, *_args) -> None:
        """Say which match is selected, or how many there are."""
        if self._notice or not self._search_settings.get_search_text():
            self._match_label.set_text(self._notice)
            return
        count = self._search_context.get_occurrences_count()
        if count == 0:
            self._match_label.set_text(_("No results"))
            return
        position = -1
        if count > 0:
            position = self._search_context.get_occurrence_position(
                *self._selected())
        if count < 0:
            self._match_label.set_text("…")
        elif position > 0:
            self._match_label.set_text(
                _("{position} of {count}").format(position=position, count=count))
        else:
            self._match_label.set_text(
                ngettext("{count} result", "{count} results", count)
                .format(count=count))

    # ── Replacing ─────────────────────────────────────────────────────────────

    def _replace_one(self, *_args) -> None:
        bounds = selection_bounds(self._buffer)
        if bounds is not None:
            start, end = bounds
            try:
                if self._search_context.replace(
                        start, end, self._replace_entry.get_text(), -1):
                    # Go on after the new text, which may hold the old word.
                    self._buffer.place_cursor(end)
            except GLib.Error:
                self._show_notice(_("Replace failed"))
                return
        self._find_next()

    def _replace_all(self, *_args) -> None:
        self._search()
        try:
            count = self._search_context.replace_all(
                self._replace_entry.get_text(), -1)
        except GLib.Error:
            self._show_notice(_("Replace failed"))
            return
        self._show_notice(_("Replaced {count}").format(count=count))

    def _show_notice(self, text: str) -> None:
        self._notice = text
        self._update_match_label()
