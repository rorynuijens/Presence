"""
bundled_fonts.py — The font files that go with a theme, one row each.
"""

from __future__ import annotations

from pathlib import Path

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

from ..app_utils import make_file_filter
from ..file_dialogs import ask_for_file
from ..handlers import connect_call
from ..i18n import _


class BundledFonts:
    """Fills *group* with the theme's font files; *add_btn* asks for another."""

    def __init__(self, group: Adw.PreferencesGroup, add_btn: Gtk.Button) -> None:
        self._group = group
        self.files: list[Path] = []
        self.rows: dict[Path, Adw.ActionRow] = {}
        connect_call(add_btn, "clicked", self.ask)

    def ask(self) -> None:
        """Have the writer choose a font file to add."""
        ask_for_file(
            self._group.get_root(), _("Add font file"),
            [make_file_filter(_("Font files (woff2, woff, ttf, otf)"),
                              "*.woff2", "*.woff", "*.ttf", "*.otf")],
            self.add)

    def add(self, path: Path) -> None:
        """Bundle *path*.  One that is there already is not added again."""
        if path in self.files:
            return
        self.files.append(path)
        valid    = "-" in path.stem
        subtitle = (
            _("Will be bundled on export") if valid
            else _("⚠ Rename to FamilyName-WeightStyle.woff2")
        )
        row = Adw.ActionRow(title=path.name, subtitle=subtitle)
        if not valid:
            row.add_css_class("error")
        remove_btn = Gtk.Button()
        remove_btn.set_child(Gtk.Image.new_from_icon_name("edit-delete-symbolic"))
        remove_btn.add_css_class("flat")
        remove_btn.set_tooltip_text(_("Remove from bundle"))
        remove_btn.update_property(
            [Gtk.AccessibleProperty.LABEL], [_("Remove {name}").format(name=path.name)]
        )
        remove_btn.set_valign(Gtk.Align.CENTER)
        connect_call(remove_btn, "clicked", self.remove, path)
        row.add_suffix(remove_btn)
        self._group.add(row)
        self.rows[path] = row

    def remove(self, path: Path) -> None:
        self.files.remove(path)
        self._group.remove(self.rows.pop(path))
