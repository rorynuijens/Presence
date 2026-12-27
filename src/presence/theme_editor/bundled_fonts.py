"""
bundled_fonts.py — The font files that go with a theme, one row each.
"""

from __future__ import annotations

from pathlib import Path

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk

from ..handlers import connect_call
from ..i18n import _


class BundledFonts:
    """Fills *group* with the theme's font files; *add_btn* asks for another."""

    def __init__(self, group: Adw.PreferencesGroup, add_btn: Gtk.Button) -> None:
        self._group = group
        self.files: list[Path] = []
        self.rows: dict[Path, Adw.ActionRow] = {}
        # The open file chooser.  A Gtk.FileDialog answered through a
        # callback is collected while it is open unless something holds it.
        self._file_dialog: Gtk.FileDialog | None = None
        connect_call(add_btn, "clicked", self.ask)

    def ask(self) -> None:
        """Have the writer choose a font file to add."""
        dialog = Gtk.FileDialog()
        dialog.set_title(_("Add font file"))
        f = Gtk.FileFilter()
        f.set_name(_("Font files (woff2, woff, ttf, otf)"))
        for pat in ("*.woff2", "*.woff", "*.ttf", "*.otf"):
            f.add_pattern(pat)
        store = Gio.ListStore.new(Gtk.FileFilter)
        store.append(f)
        dialog.set_filters(store)
        self._file_dialog = dialog
        dialog.open(self._group.get_root(), None, self._on_chosen)

    def _on_chosen(self, dialog, result) -> None:
        self._file_dialog = None
        try:
            gfile = dialog.open_finish(result)
        except GLib.Error:
            return
        path_str = gfile.get_path()
        if path_str:
            self.add(Path(path_str))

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
