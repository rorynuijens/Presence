"""
settings_dialog.py — Application preferences dialog.

Contains SettingsDialog (Adw.PreferencesDialog with two pages:
Presentation and Editor).

The rows and their text are in ``ui/settings-dialog.blp``; this module fills
in the saved values and acts on what changes.
"""
from __future__ import annotations

import logging

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw

from .handlers import connect
from .i18n import _
from .session import load_editor_prefs, save_editor_prefs
from .motion import reduces_motion
from .prefs import PresentationPrefs
from .resources import ui_path

from typing import TYPE_CHECKING, Protocol
if TYPE_CHECKING:
    from .converter import Converter
    from .editor import Editor


class SettingsHost(Protocol):
    """
    What the Preferences dialog needs from the window it opens over.

    The presentation settings are not here: they are handed in as a
    ``PresentationPrefs``, which owns them, so a change reaches every
    window.  ``test_host_protocols.py`` holds the dialog to this list.
    """

    editor:    Editor
    converter: Converter

log = logging.getLogger(__name__)

# ── Settings dialog ───────────────────────────────────────────────────────────

@Gtk.Template(resource_path=ui_path("settings-dialog"))
class SettingsDialog(Adw.PreferencesDialog):
    """
    Two-page Preferences dialog — the app's settings, not the document's.

    Presentation — target duration, speaking rate
    Editor       — font size, GtkSource toggles, convert on save

    Theme, aspect ratio and logo are properties of the deck and live in the
    inspector, which writes them into the document's frontmatter.

    Installing, editing and removing themes was a third page here.  A theme
    library is content rather than a setting, and keeping it under Settings
    split the subject in two: the inspector chose a theme, this dialog made
    one.  It is now a page of the inspector's own theme chooser.
    """

    __gtype_name__ = "PresenceSettingsDialog"

    _presentation_page: Adw.PreferencesPage = Gtk.Template.Child("presentation_page")
    _timer_spin_row:    Adw.SpinRow   = Gtk.Template.Child("timer_row")
    _rate_spin_row:     Adw.SpinRow   = Gtk.Template.Child("rate_row")
    _crossfade_row:     Adw.SwitchRow = Gtk.Template.Child("crossfade_row")

    _editor_page:       Adw.PreferencesPage = Gtk.Template.Child("editor_page")
    _font_spin_row:     Adw.SpinRow   = Gtk.Template.Child("font_row")
    _ll_spin_row:       Adw.SpinRow   = Gtk.Template.Child("line_length_row")
    _syntax_highlight_row: Adw.SwitchRow = Gtk.Template.Child("syntax_highlight_row")
    _line_numbers_row:  Adw.SwitchRow = Gtk.Template.Child("line_numbers_row")
    _highlight_line_row: Adw.SwitchRow = Gtk.Template.Child("highlight_line_row")
    _auto_indent_row:   Adw.SwitchRow = Gtk.Template.Child("auto_indent_row")
    _spaces_tabs_row:   Adw.SwitchRow = Gtk.Template.Child("spaces_tabs_row")
    _auto_convert_row:  Adw.SwitchRow = Gtk.Template.Child("auto_convert_row")

    def __init__(self, parent: SettingsHost, prefs: PresentationPrefs) -> None:
        super().__init__()
        self._parent = parent
        self._prefs  = prefs
        # The editor's switches, by the key each is saved under.
        self._switch_rows: dict[str, Adw.SwitchRow] = {
            "syntax_highlight": self._syntax_highlight_row,
            "line_numbers":     self._line_numbers_row,
            "highlight_line":   self._highlight_line_row,
            "auto_indent":      self._auto_indent_row,
            "spaces_tabs":      self._spaces_tabs_row,
        }
        # Values first, signals second: a handler saves what it is told, so
        # one connected earlier would save every setting on opening.
        self._show_saved_values()
        self._connect_rows()

    def _show_saved_values(self) -> None:
        """Set every row to what is in force now."""
        pres = self._prefs.as_dict()
        self._timer_spin_row.set_value(pres.get("timer_minutes", 0))
        self._rate_spin_row.set_value(pres.get("speaking_rate", 110))
        self._crossfade_row.set_active(bool(pres.get("crossfade", False)))
        self._auto_convert_row.set_active(pres.get("auto_convert", False))
        if reduces_motion():
            # A switch that is on and does nothing reads as broken, so the
            # subtitle says which way the system is set now.
            self._crossfade_row.set_subtitle(
                _("Your system is set to reduce motion, so slides cut "
                  "instead."))

        saved = load_editor_prefs()
        self._font_spin_row.set_value(self._parent.editor.get_font_size())
        self._ll_spin_row.set_value(saved.get("line_length", 64))
        for key, row in self._switch_rows.items():
            row.set_active(saved.get(key, True))

    def _connect_rows(self) -> None:
        """Act on each row from here on."""
        for row, handler in (
            (self._timer_spin_row, self._on_timer_target_changed),
            (self._rate_spin_row,  self._on_speaking_rate_changed),
            (self._font_spin_row,  self._on_font_size_spin_row),
            (self._ll_spin_row,    self._on_line_length_spin_row),
        ):
            connect(row, "notify::value", handler)
        connect(
            self._crossfade_row, "notify::active", self._on_crossfade_toggled)
        connect(
            self._auto_convert_row, "notify::active", self._on_auto_convert_toggled)
        for key, row in self._switch_rows.items():
            connect(row, "notify::active", self._on_editor_toggle, key)

    # ── Signal handlers ───────────────────────────────────────────────────────

    # Every window is told by the prefs themselves (PresentationPrefs.update
    # saves and notifies), so nothing here reaches past the dialog.

    def _on_timer_target_changed(self, row: Adw.SpinRow, _param) -> None:
        self._prefs.update(timer_minutes=int(row.get_value()))

    def _on_auto_convert_toggled(self, row: Adw.SwitchRow, _param) -> None:
        self._prefs.update(auto_convert=row.get_active())

    def _on_crossfade_toggled(self, row: Adw.SwitchRow, _param) -> None:
        self._prefs.update(crossfade=row.get_active())

    def _on_speaking_rate_changed(self, row: Adw.SpinRow, _param) -> None:
        self._prefs.update(speaking_rate=int(row.get_value()))

    def _on_font_size_spin_row(self, row: Adw.SpinRow, _param) -> None:
        pt = int(row.get_value())
        self._parent.editor.set_font_size(pt)
        self._save_prefs()

    def _on_line_length_spin_row(self, row: Adw.SpinRow, _param) -> None:
        cols = int(row.get_value())
        self._parent.editor.set_line_length(cols)
        self._save_prefs()

    def _on_editor_toggle(self, row: Adw.SwitchRow, _param,
                          key: str) -> None:
        enabled = row.get_active()
        editor = self._parent.editor
        {
            "syntax_highlight": editor.set_syntax_highlight,
            "line_numbers":     editor.set_line_numbers,
            "highlight_line":   editor.set_highlight_current_line,
            "auto_indent":      editor.set_auto_indent,
            "spaces_tabs":      editor.set_spaces_instead_of_tabs,
        }[key](enabled)
        self._save_prefs()

    def _save_prefs(self) -> None:
        sw = self._switch_rows
        save_editor_prefs({
            "theme":            self._parent.converter.theme,
            "ratio":            self._parent.converter.ratio,
            "logo":             str(self._parent.converter.logo_path or ""),
            "font_size":        self._parent.editor.get_font_size(),
            "line_length":      self._parent.editor.get_line_length(),
            "syntax_highlight": sw["syntax_highlight"].get_active(),
            "line_numbers":     sw["line_numbers"].get_active(),
            "highlight_line":   sw["highlight_line"].get_active(),
            "auto_indent":      sw["auto_indent"].get_active(),
            "spaces_tabs":      sw["spaces_tabs"].get_active(),
        })
