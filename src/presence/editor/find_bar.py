"""
find_bar.py — Find and replace.
"""

from __future__ import annotations

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GObject, Gtk

from ..i18n import _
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
            self._search_entry.connect("search-changed", self._on_search_changed)
            self._search_entry.connect("activate", self._find_next)
            self._previous_btn.connect("clicked", self._find_prev)
            self._next_btn.connect("clicked", self._find_next)
            self._case_btn.connect("toggled", self._on_case_toggled)
            self._regex_btn.connect("toggled", self._on_regex_toggled)
            self._replace_entry.connect("activate", self._replace_one)
            self._replace_btn.connect("clicked", self._replace_one)
            self._replace_all_btn.connect("clicked", self._replace_all)
        self._close_btn.connect("clicked", lambda *_args: self.emit("close"))

        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._on_key)
        self.add_controller(keys)

    def open(self, replace: bool) -> None:
        """Take the keyboard, with the replace row or without it."""
        self._replace_row.set_visible(replace)
        self._search_entry.grab_focus()
        if not replace:
            selected, has_sel = selected_text(self._buffer)
            if has_sel:
                self._search_entry.set_text(selected)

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

    def _on_search_changed(self, entry: Gtk.SearchEntry) -> None:
        self._search_settings.set_search_text(entry.get_text())
        self._update_match_label()

    def _on_case_toggled(self, button: Gtk.ToggleButton) -> None:
        self._search_settings.set_case_sensitive(button.get_active())
        self._update_match_label()

    def _on_regex_toggled(self, button: Gtk.ToggleButton) -> None:
        self._search_settings.set_regex_enabled(button.get_active())
        self._update_match_label()

    def _find_next(self, *_args) -> None:
        self._select_match(self._search_context.forward)

    def _find_prev(self, *_args) -> None:
        self._select_match(self._search_context.backward)

    def _select_match(self, search) -> None:
        """Select the match *search* finds from the cursor, if there is one."""
        cursor = self._buffer.get_iter_at_mark(self._buffer.get_insert())
        found, start, end, _wrapped = search(cursor)
        if found:
            self._buffer.select_range(start, end)
            self._view.scroll_to_iter(start, 0.1, True, 0.5, 0.5)
        self._update_match_label()

    def _update_match_label(self) -> None:
        count = self._search_context.get_occurrences_count()
        if not self._search_settings.get_search_text():
            self._match_label.set_text("")
        elif count == 0:
            self._match_label.set_text(_("No results"))
        elif count == -1:
            self._match_label.set_text("…")
        else:
            self._match_label.set_text(
                f"{count} result{'s' if count != 1 else ''}")

    # ── Replacing ─────────────────────────────────────────────────────────────

    def _replace_one(self, *_args) -> None:
        replacement = self._replace_entry.get_text()
        bounds = selection_bounds(self._buffer)
        if bounds is not None:
            start, end = bounds
            try:
                self._search_context.replace(start, end, replacement, -1)
            except Exception:
                self._match_label.set_text(_("Replace failed"))
                return
        self._find_next()

    def _replace_all(self, *_args) -> None:
        try:
            count = self._search_context.replace_all(
                self._replace_entry.get_text(), -1)
            self._match_label.set_text(f"Replaced {count}")
        except Exception:
            self._match_label.set_text("Error")
