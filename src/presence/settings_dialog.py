"""
settings_dialog.py — Application preferences dialog.

Contains SettingsDialog (Adw.PreferencesDialog with two pages:
Presentation and Editor).

Kept separate from window.py to honour single-responsibility and make each
class independently testable.
"""
from __future__ import annotations

import logging

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw

from .i18n import _
from .session import load_editor_prefs, save_editor_prefs
from .motion import reduces_motion
from .prefs import PresentationPrefs

from typing import TYPE_CHECKING, Protocol
if TYPE_CHECKING:
    from .converter import Converter
    from .editor import Editor


class SettingsHost(Protocol):
    """
    What the Preferences dialog needs from the window it opens over.

    The presentation settings are not here: they are handed in as a
    ``PresentationPrefs``, which owns them.  The dialog used to write them
    onto the window's private fields, which changed them for that window
    alone.  ``test_host_protocols.py`` holds the dialog to this list.
    """

    editor:    "Editor"
    converter: "Converter"

log = logging.getLogger(__name__)

# ── Settings dialog ───────────────────────────────────────────────────────────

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

    def __init__(self, parent: SettingsHost, prefs: PresentationPrefs) -> None:
        super().__init__()
        self._parent = parent
        self._prefs  = prefs

        prefs = load_editor_prefs()

        # ── Page 1: Presentation ──────────────────────────────────────────────
        # Theme, aspect ratio and logo used to live here as well as in the
        # inspector.  They belong to the document — the inspector writes them
        # into its frontmatter — and a second copy in Preferences could only
        # set this machine's default, so on any deck that pinned `theme:` the
        # grid moved, a build ran, and the slides came back unchanged.  One
        # setting, one home: the document's own properties are the
        # inspector's, and what is left here is the app's.
        prefs_page = Adw.PreferencesPage()
        prefs_page.set_title(_("Presentation"))
        prefs_page.set_icon_name("view-paged-symbolic")
        self.add(prefs_page)

        pres_group = Adw.PreferencesGroup(title=_("Timing"))
        pres_group.set_description(
            _("Used by the presenter timer and the strip's per-slide estimates")
        )
        prefs_page.add(pres_group)

        pres_prefs = self._prefs.as_dict()

        # Target duration — 0 means no target (count-up only)
        timer_row = Adw.SpinRow.new(
            Gtk.Adjustment(
                value=float(pres_prefs.get("timer_minutes", 0)),
                lower=0, upper=180, step_increment=1, page_increment=5,
            ),
            climb_rate=1, digits=0,
        )
        timer_row.set_title(_("Target duration"))
        timer_row.set_subtitle(
            _("Minutes — presenter timer counts down from this target (0 = count up)")
        )
        timer_row.connect("notify::value", self._on_timer_target_changed)
        self._timer_spin_row = timer_row
        pres_group.add(timer_row)

        # Speaking rate SpinRow
        rate_row = Adw.SpinRow.new(
            Gtk.Adjustment(
                value=float(pres_prefs.get('speaking_rate', 110)),
                lower=60, upper=250, step_increment=5, page_increment=20,
            ),
            climb_rate=1, digits=0,
        )
        rate_row.set_title(_('Speaking rate'))
        rate_row.set_subtitle(_('Words per minute used to estimate presentation time'))
        rate_row.connect('notify::value', self._on_speaking_rate_changed)
        self._rate_spin_row = rate_row
        pres_group.add(rate_row)

        # What the room sees between slides.
        show_group = Adw.PreferencesGroup(title=_("Slideshow"))
        prefs_page.add(show_group)
        # The subtitle says which way the system is set now, because a
        # switch that is on and does nothing reads as broken.
        fade_row = Adw.SwitchRow(
            title=_("Crossfade between slides"),
            subtitle=(_("Your system is set to reduce motion, so slides cut "
                      "instead.") if reduces_motion() else
                      _("Fade the audience screen from one slide or step to "
                      "the next. Slides cut instead while the system "
                      "reduces motion.")),
        )
        fade_row.set_active(bool(pres_prefs.get("crossfade", False)))
        fade_row.connect("notify::active", self._on_crossfade_toggled)
        self._crossfade_row = fade_row
        show_group.add(fade_row)

        # ── Page 2: Editor ────────────────────────────────────────────────────
        editor_page = Adw.PreferencesPage()
        editor_page.set_title(_("Editor"))
        editor_page.set_icon_name("text-editor-symbolic")
        self.add(editor_page)

        # Appearance group
        appearance_group = Adw.PreferencesGroup(title=_("Appearance"))
        appearance_group.set_description(
            _("Visual style of the editor — does not affect generated slides")
        )
        editor_page.add(appearance_group)

        # Font size
        font_row = Adw.SpinRow.new(
            Gtk.Adjustment(
                value=parent.editor.get_font_size(),
                lower=8, upper=32, step_increment=1, page_increment=2,
            ),
            climb_rate=1, digits=0,
        )
        font_row.set_title(_("Font size"))
        font_row.set_subtitle(_("Point size, 8–32 pt"))
        font_row.connect("notify::value", self._on_font_size_spin_row)
        self._font_spin_row = font_row
        appearance_group.add(font_row)

        # Line length guide
        ll_row = Adw.SpinRow.new(
            Gtk.Adjustment(
                value=float(prefs.get('line_length', 64)),
                lower=0, upper=120, step_increment=1, page_increment=10,
            ),
            climb_rate=1, digits=0,
        )
        ll_row.set_title(_('Line length guide'))
        ll_row.set_subtitle(_('Column ruler in editor — 0 to hide'))
        ll_row.connect('notify::value', self._on_line_length_spin_row)
        self._ll_spin_row = ll_row
        appearance_group.add(ll_row)

        # Behaviour group
        behaviour_group = Adw.PreferencesGroup(title=_("Behaviour"))
        behaviour_group.set_description(
            _("How the editor responds while you write")
        )
        editor_page.add(behaviour_group)

        self._switch_rows: dict[str, Adw.SwitchRow] = {}
        editor_toggles = [
            ("syntax_highlight", _("Syntax highlighting"),
             _("Colour-code Markdown as you type"),
             prefs.get("syntax_highlight", True)),
            ("line_numbers", _("Line numbers"),
             _("Show line numbers in the left margin"),
             prefs.get("line_numbers", True)),
            ("highlight_line", _("Highlight current line"),
             _("Subtle background on the line containing the cursor"),
             prefs.get("highlight_line", True)),
            ("auto_indent", "Auto-indent",
             _("Match indentation of the previous line on Enter"),
             prefs.get("auto_indent", True)),
            ("spaces_tabs", _("Spaces instead of tabs"),
             _("Insert spaces when Tab is pressed"),
             prefs.get("spaces_tabs", True)),
        ]
        for key, title, subtitle, initial in editor_toggles:
            row = Adw.SwitchRow(title=title, subtitle=subtitle)
            row.set_active(initial)
            row.connect("notify::active", self._on_editor_toggle, key)
            self._switch_rows[key] = row
            behaviour_group.add(row)

        # Auto-convert on save (not in editor_toggles because it is a
        # presentation setting, owned by PresentationPrefs, not an editor one)
        auto_row = Adw.SwitchRow(
            title=_("Convert on save"),
            subtitle=_("Rebuild the PDF automatically every time the file is saved"),
        )
        auto_row.set_active(pres_prefs.get("auto_convert", False))
        auto_row.connect("notify::active", self._on_auto_convert_toggled)
        behaviour_group.add(auto_row)

    # ── Signal handlers ───────────────────────────────────────────────────────

    # Every window is told by the prefs themselves (PresentationPrefs.update
    # saves and notifies), so nothing here reaches past the dialog.

    def _on_timer_target_changed(self, row: "Adw.SpinRow", _param) -> None:
        self._prefs.update(timer_minutes=int(row.get_value()))

    def _on_auto_convert_toggled(self, row: Adw.SwitchRow, _param) -> None:
        self._prefs.update(auto_convert=row.get_active())

    def _on_crossfade_toggled(self, row: Adw.SwitchRow, _param) -> None:
        self._prefs.update(crossfade=row.get_active())

    def _on_speaking_rate_changed(self, row: "Adw.SpinRow", _param) -> None:
        self._prefs.update(speaking_rate=int(row.get_value()))

    def _on_font_size_spin_row(self, row: "Adw.SpinRow", _param) -> None:
        pt = int(row.get_value())
        self._parent.editor.set_font_size(pt)
        self._save_prefs()

    def _on_line_length_spin_row(self, row: "Adw.SpinRow", _param) -> None:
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
