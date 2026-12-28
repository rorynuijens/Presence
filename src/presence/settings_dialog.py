"""
settings_dialog.py — Application preferences dialog.

Contains SettingsDialog (Adw.PreferencesDialog with two pages:
Presentation and Editor).

The rows and their text are in ``ui/settings-dialog.blp``; this module fills
in the saved values and acts on what changes.
"""
from __future__ import annotations

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw

from .handlers import connect
from .i18n import _
from .motion import reduces_motion
from .prefs import EditorPrefs, PresentationPrefs
from .resources import ui_path

# ── Settings dialog ───────────────────────────────────────────────────────────

@Gtk.Template(resource_path=ui_path("settings-dialog"))
class SettingsDialog(Adw.PreferencesDialog):
    """
    Two-page Preferences dialog — the app's settings, not the document's.

    Presentation — talk length, speaking rate, crossfade, when the PDF is built
    Editor       — how it looks, and what it does while typing

    It is handed the settings themselves and no window: they save each change
    and tell every window about it.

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

    def __init__(self, prefs: PresentationPrefs, editor: EditorPrefs) -> None:
        super().__init__()
        self._prefs  = prefs
        self._editor = editor
        # The editor's switches, by the name of each setting.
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
        self._timer_spin_row.set_value(self._prefs.timer_minutes)
        self._rate_spin_row.set_value(self._prefs.speaking_rate)
        self._crossfade_row.set_active(self._prefs.crossfade)
        self._auto_convert_row.set_active(self._prefs.auto_convert)
        if reduces_motion():
            # A switch that is on and does nothing reads as broken, so the
            # subtitle says which way the system is set now.
            self._crossfade_row.set_subtitle(
                _("Your system is set to reduce motion, so slides cut "
                  "instead."))

        self._font_spin_row.set_value(self._editor.font_size)
        self._ll_spin_row.set_value(self._editor.line_length)
        for name, row in self._switch_rows.items():
            row.set_active(getattr(self._editor, name))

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
        for name, row in self._switch_rows.items():
            connect(row, "notify::active", self._on_editor_toggle, name)

    # ── Signal handlers ───────────────────────────────────────────────────────

    def _on_timer_target_changed(self, row: Adw.SpinRow, _param) -> None:
        self._prefs.update(timer_minutes=int(row.get_value()))

    def _on_auto_convert_toggled(self, row: Adw.SwitchRow, _param) -> None:
        self._prefs.update(auto_convert=row.get_active())

    def _on_crossfade_toggled(self, row: Adw.SwitchRow, _param) -> None:
        self._prefs.update(crossfade=row.get_active())

    def _on_speaking_rate_changed(self, row: Adw.SpinRow, _param) -> None:
        self._prefs.update(speaking_rate=int(row.get_value()))

    def _on_font_size_spin_row(self, row: Adw.SpinRow, _param) -> None:
        self._editor.update(font_size=int(row.get_value()))

    def _on_line_length_spin_row(self, row: Adw.SpinRow, _param) -> None:
        self._editor.update(line_length=int(row.get_value()))

    def _on_editor_toggle(self, row: Adw.SwitchRow, _param, name: str) -> None:
        self._editor.update(**{name: row.get_active()})
