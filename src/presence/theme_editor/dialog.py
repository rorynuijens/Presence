"""
dialog.py — The theme editor's dialog.

One dialog for a new theme and an edited one alike.  A wizard is for a
one-off sequential task; editing a theme is one object with a dozen
properties, revisited a field at a time.  So the sections are groups on one
page, in ``ui/theme-editor.blp``, and the less common fields are behind
disclosures.

The dialog holds the theme.  Every row reports into it, and the preview asks
it what to draw.  A built-in theme opens with the form insensitive and a
banner offering a copy to edit.
"""

from __future__ import annotations

import dataclasses
import tempfile
import threading
from pathlib import Path
from typing import Protocol
from collections.abc import Callable

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk

from ..document_questions import ask_save_changes
from ..i18n import _
from ..resources import ui_path
from ..slides.archive import write_zip
from ..slides.theme_install import save_theme, stage_theme, theme_fonts
from ..slides.themes import BUILTIN_THEMES, Theme
from .css_view import css_view
from .font_popover import FontPopover
from .form import (CALLOUT_KINDS, FONTS, PRESETS, auto_slug, initial_theme,
                   load_custom_css, slug_problem, theme_json)
from .preview import ThemePreview
from .rows import CalloutRow, ColourRow, FontButton, PaletteButton


class ThemeEditorHost(Protocol):
    """
    What the theme editor needs from the window it opens over: a way to say
    a theme was installed.  ``test_host_protocols.py`` holds the editor to this list.
    """

    def show_toast(self, message: str, timeout: int = 4, **kwargs) -> None: ...


@Gtk.Template(resource_path=ui_path("theme-editor"))
class ThemeEditor(Adw.Dialog):
    """
    Create or edit one theme.

    Parameters
    ----------
    parent_window:
        The window the dialog is presented against (MainWindow).
    existing_theme:
        Pre-populate from this theme when editing.  None for a new theme.
    on_installed:
        Called on the main thread after a successful install.
    """

    __gtype_name__ = "PresenceThemeEditor"

    _toolbar:     Adw.ToolbarView = Gtk.Template.Child("toolbar")
    _header:      Adw.HeaderBar = Gtk.Template.Child("header")
    _cancel_btn:  Gtk.Button    = Gtk.Template.Child("cancel_btn")
    _install_btn: Gtk.Button    = Gtk.Template.Child("install_btn")
    _export_btn:  Gtk.Button    = Gtk.Template.Child("export_btn")
    _banner:      Adw.Banner    = Gtk.Template.Child("builtin_banner")
    _form:        Adw.PreferencesPage = Gtk.Template.Child("form")
    _preview:     ThemePreview  = Gtk.Template.Child("preview")

    _name_row:   Adw.EntryRow = Gtk.Template.Child("name_row")
    _slug_row:   Adw.EntryRow = Gtk.Template.Child("slug_row")
    _author_row: Adw.EntryRow = Gtk.Template.Child("author_row")
    _desc_row:   Adw.EntryRow = Gtk.Template.Child("desc_row")

    _palettes:          Gtk.FlowBox = Gtk.Template.Child("palettes")
    _bg_row:            ColourRow   = Gtk.Template.Child("bg_row")
    _fg_row:            ColourRow   = Gtk.Template.Child("fg_row")
    _accent_row:        ColourRow   = Gtk.Template.Child("accent_row")
    _accent2_row:       ColourRow   = Gtk.Template.Child("accent2_row")
    _heading_color_row: ColourRow   = Gtk.Template.Child("heading_color_row")
    _code_bg_row:       ColourRow   = Gtk.Template.Child("code_bg_row")
    _match_btn:         Gtk.Button  = Gtk.Template.Child("match_btn")
    _invert_btn:        Gtk.Button  = Gtk.Template.Child("invert_btn")
    _title_bg_row:      ColourRow   = Gtk.Template.Child("title_bg_row")
    _title_fg_row:      ColourRow   = Gtk.Template.Child("title_fg_row")
    _title_accent_row:  ColourRow   = Gtk.Template.Child("title_accent_row")

    _fonts:            Gtk.FlowBox    = Gtk.Template.Child("fonts")
    _body_font_row:    Adw.EntryRow   = Gtk.Template.Child("body_font_row")
    _body_font_btn:    Gtk.Button     = Gtk.Template.Child("body_font_btn")
    _heading_font_row: Adw.EntryRow   = Gtk.Template.Child("heading_font_row")
    _heading_font_btn: Gtk.Button     = Gtk.Template.Child("heading_font_btn")
    _mono_font_row:    Adw.EntryRow   = Gtk.Template.Child("mono_font_row")
    _mono_font_btn:    Gtk.Button     = Gtk.Template.Child("mono_font_btn")
    _size_spin:        Gtk.SpinButton = Gtk.Template.Child("size_spin")
    _pygments_drop:    Gtk.DropDown   = Gtk.Template.Child("pygments_drop")

    _tip_row:       CalloutRow = Gtk.Template.Child("tip_row")
    _info_row:      CalloutRow = Gtk.Template.Child("info_row")
    _warning_row:   CalloutRow = Gtk.Template.Child("warning_row")
    _danger_row:    CalloutRow = Gtk.Template.Child("danger_row")
    _fonts_group:   Adw.PreferencesGroup = Gtk.Template.Child("fonts_group")
    _add_font_btn:  Gtk.Button           = Gtk.Template.Child("add_font_btn")
    _css_expander:  Adw.ExpanderRow      = Gtk.Template.Child("css_expander")
    _css_scroll:    Gtk.ScrolledWindow   = Gtk.Template.Child("css_scroll")

    def __init__(
        self,
        parent_window,
        existing_theme: Theme | None = None,
        on_installed:   Callable[[Theme], None] | None = None,
    ) -> None:
        super().__init__()

        self._parent_window = parent_window
        self._on_installed  = on_installed
        self._editing       = existing_theme
        self._is_builtin    = (
            existing_theme is not None
            and existing_theme.slug in BUILTIN_THEMES
        )

        self._theme           = initial_theme(existing_theme)
        self._custom_css: str = load_custom_css(existing_theme)
        # A new theme's identifier follows its name until the writer types
        # one; an existing theme's is left alone, because it names the
        # directory the theme is installed in.  A flag, not a comparison
        # with the slug the dialog opened with: that comparison would stop
        # following after the first keystroke.
        self._slug_touched  = existing_theme is not None
        self._syncing_slug  = False
        self._font_files: list[Path] = []
        self._slug_error_icon = None
        self._font_rows: dict[Path, Adw.ActionRow] = {}
        # The open file chooser.  A Gtk.FileDialog answered through a
        # callback is collected while it is open unless something holds it.
        self._file_dialog: Gtk.FileDialog | None = None

        # The rows that show one field each, by the field's name.
        self._title_rows = {"title_bg": self._title_bg_row,
                            "title_fg": self._title_fg_row,
                            "title_accent": self._title_accent_row}
        self._extra_rows = {"accent2": self._accent2_row,
                            "heading_color": self._heading_color_row,
                            "code_bg": self._code_bg_row}
        self._font_rows_by_field = {"body_font": self._body_font_row,
                                    "heading_font": self._heading_font_row,
                                    "mono_font": self._mono_font_row}
        self._callout_rows = {kind: getattr(self, f"_{kind}_row")
                              for kind in CALLOUT_KINDS}

        if existing_theme is not None:
            self.set_title(_("Edit theme — {name}").format(name=existing_theme.name))
            self._install_btn.set_label(_("Save"))
        if self._is_builtin:
            self._header.remove(self._install_btn)
            self._header.remove(self._export_btn)
            self._form.set_sensitive(False)
        else:
            self._toolbar.remove(self._banner)

        # Each fills its fields in before it listens to them.
        self._start_header()
        self._start_identity()
        self._start_colours()
        self._start_typography()
        self._start_extras()
        self._preview.start(lambda: (self._theme, self._custom_css))
        # What there is to lose when the dialog closes: see _on_close_attempt.
        self._as_opened = self._contents()
        self.set_can_close(False)
        self.connect("close-attempt", self._on_close_attempt)
        # "closed" rather than "destroy": a dialog that is closed is
        # unparented, not disposed, so the destroy handler may never run.
        self.connect("closed", self._on_destroy)

    # ── Closing ───────────────────────────────────────────────────────────────

    def _contents(self) -> tuple:
        """Everything the writer can change here, to compare."""
        return self._theme, self._custom_css, tuple(self._font_files)

    def _on_close_attempt(self, *_args) -> None:
        """Cancel, Escape or the window's own close: ask before losing work."""
        if self._contents() == self._as_opened:
            self.force_close()
            return
        ask_save_changes(self, self._theme.name,
                         on_save=self._on_install, on_discard=self.force_close)

    # ── Filling the form in ───────────────────────────────────────────────────

    def _start_header(self) -> None:
        self._cancel_btn.connect("clicked", lambda *_args: self.close())
        self._install_btn.connect("clicked", self._on_install)
        self._export_btn.connect("clicked", self._on_export_zip)
        self._banner.connect("button-clicked", self._on_fork)

    def _start_identity(self) -> None:
        for row, text, handler in (
            (self._name_row,   self._theme.name,        self._on_name_changed),
            (self._slug_row,   self._theme.slug,        self._on_slug_changed),
            (self._author_row, self._theme.author,      self._on_meta_changed),
            (self._desc_row,   self._theme.description, self._on_meta_changed),
        ):
            row.set_text(text)
            row.connect("changed", handler)

    def _start_colours(self) -> None:
        self._preset_btns: list[Gtk.Button] = []
        for i, (label, bg, _fg, accent, _tbg, _tfg) in enumerate(PRESETS):
            btn = PaletteButton(label, bg, accent)
            btn.connect("clicked", self._on_preset_clicked, i)
            self._preset_btns.append(btn)
            self._palettes.append(btn)

        rows = {"bg": self._bg_row, "fg": self._fg_row,
                "accent": self._accent_row,
                **self._extra_rows, **self._title_rows}
        for field, row in rows.items():
            row.start(getattr(self._theme, field, "") or "",
                      lambda v, f=field: self._on_colour_changed(f, v))
        self._match_btn.connect("clicked", lambda *_args: self._apply_title_style(False))
        self._invert_btn.connect("clicked", lambda *_args: self._apply_title_style(True))

    def _start_typography(self) -> None:
        for i, (label, stack, sample) in enumerate(FONTS):
            btn = FontButton(label, stack, sample)
            btn.connect("clicked", self._on_font_preset_clicked, i)
            self._fonts.append(btn)

        buttons = {"body_font": self._body_font_btn,
                   "heading_font": self._heading_font_btn,
                   "mono_font": self._mono_font_btn}
        for field, row in self._font_rows_by_field.items():
            row.set_text(getattr(self._theme, field))
            row.connect("changed", lambda r, f=field:
                        self._on_simple_change(f, r.get_text()))
            buttons[field].connect("clicked", lambda btn, r=row:
                                   self._open_font_popover(btn, r))
        self._heading_font_row.connect(
            "realize", lambda r: self._set_placeholder(r, _("Same as body font")))

        self._size_spin.set_value(self._theme.base_size)
        self._size_spin.connect(
            "value-changed",
            lambda s: self._on_simple_change("base_size", int(s.get_value())),
        )

        try:
            from pygments.styles import get_all_styles
            styles = sorted(get_all_styles())
        except Exception:
            styles = ["friendly", "monokai", "vs", "tango"]
        self._pygments_drop.set_model(Gtk.StringList.new(styles))
        if self._theme.pygments_style in styles:
            self._pygments_drop.set_selected(styles.index(self._theme.pygments_style))
        self._pygments_drop.connect(
            "notify::selected",
            lambda d, _param: self._on_simple_change(
                "pygments_style", styles[d.get_selected()]
            ),
        )

    def _start_extras(self) -> None:
        """The callouts, the bundled fonts and the custom stylesheet."""
        for kind, row in self._callout_rows.items():
            row.start(
                getattr(self._theme, f"callout_{kind}"),
                getattr(self._theme, f"callout_icon_{kind}"),
                on_colours=lambda t, k=kind: self._on_callout_changed(k, t),
                on_icon=lambda v, k=kind: self._on_icon_changed(k, v),
            )
        self._add_font_btn.connect("clicked", self._on_add_font)
        # The theme's own fonts, whether or not it also has a theme.css.
        if self._editing:
            for f in theme_fonts(self._editing):
                self._add_font_row(f)
        self._css_expander.set_expanded(bool(self._custom_css.strip()))
        self._css_scroll.set_child(css_view(self._custom_css, self._on_css_changed))

    @staticmethod
    def _set_placeholder(row: Adw.EntryRow, placeholder: str) -> None:
        def _walk(widget):
            if isinstance(widget, Gtk.Text):
                widget.set_placeholder_text(placeholder)
                return True
            child = widget.get_first_child()
            while child:
                if _walk(child):
                    return True
                child = child.get_next_sibling()
            return False
        _walk(row)

    def _open_font_popover(self, anchor: Gtk.Widget, row: Adw.EntryRow) -> None:
        FontPopover(anchor, row.set_text).open()

    # ── Signal handlers ───────────────────────────────────────────────────────

    def _on_name_changed(self, row: Adw.EntryRow) -> None:
        name = row.get_text()
        if self._slug_touched:
            self._theme = dataclasses.replace(self._theme, name=name)
        else:
            slug = auto_slug(name)
            self._syncing_slug = True
            try:
                self._slug_row.set_text(slug)
            finally:
                self._syncing_slug = False
            self._theme = dataclasses.replace(self._theme, name=name, slug=slug)
        self._validate_slug(self._theme.slug)
        self._preview.schedule()

    def _on_slug_changed(self, row: Adw.EntryRow) -> None:
        if not self._syncing_slug:
            self._slug_touched = True
        slug = row.get_text().strip()
        self._theme = dataclasses.replace(self._theme, slug=slug)
        self._validate_slug(slug)

    def _on_meta_changed(self, *_) -> None:
        self._theme = dataclasses.replace(
            self._theme,
            author=self._author_row.get_text(),
            description=self._desc_row.get_text(),
        )

    def _on_colour_changed(self, field: str, value: str) -> None:
        self._theme = dataclasses.replace(self._theme, **{field: value})
        self._preview.update_contrast()
        self._preview.schedule()

    def _on_preset_clicked(self, _btn: Gtk.Button, idx: int) -> None:
        """Fill every colour the preset owns, and show it in the rows."""
        _label, bg, fg, accent, title_bg, title_fg = PRESETS[idx]
        self._theme = dataclasses.replace(
            self._theme,
            bg=bg, fg=fg, accent=accent,
            title_bg=title_bg, title_fg=title_fg,
        )
        self._bg_row.set_colour(bg)
        self._fg_row.set_colour(fg)
        self._accent_row.set_colour(accent)
        self._title_rows["title_bg"].set_colour(title_bg)
        self._title_rows["title_fg"].set_colour(title_fg)
        self._preview.update_contrast()
        self._preview.schedule()

    def _apply_title_style(self, invert: bool) -> None:
        bg = self._theme.fg if invert else self._theme.bg
        fg = self._theme.bg if invert else self._theme.fg
        self._theme = dataclasses.replace(self._theme, title_bg=bg, title_fg=fg)
        self._title_rows["title_bg"].set_colour(bg)
        self._title_rows["title_fg"].set_colour(fg)
        self._preview.update_contrast()
        self._preview.schedule()

    def _on_font_preset_clicked(self, _btn: Gtk.Button, idx: int) -> None:
        _label, stack, _sample = FONTS[idx]
        self._theme = dataclasses.replace(self._theme, body_font=stack)
        # The entry row's own "changed" handler writes the same value back.
        self._font_rows_by_field["body_font"].set_text(stack)
        self._preview.schedule()

    def _on_callout_changed(self, kind: str, triple: tuple) -> None:
        self._theme = dataclasses.replace(
            self._theme, **{f"callout_{kind}": triple}
        )
        self._preview.schedule()

    def _on_icon_changed(self, kind: str, value: str) -> None:
        icon = value.replace("'", "")[:4]
        self._theme = dataclasses.replace(
            self._theme, **{f"callout_icon_{kind}": icon}
        )
        self._preview.schedule()

    def _on_simple_change(self, field: str, value) -> None:
        self._theme = dataclasses.replace(self._theme, **{field: value})
        self._preview.schedule()

    def _on_css_changed(self, buf) -> None:
        self._custom_css = buf.get_text(
            buf.get_start_iter(), buf.get_end_iter(), True
        )
        self._preview.schedule()

    def _on_add_font(self, *_args) -> None:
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
        dialog.open(self.get_root(), None, self._on_font_chosen)

    def _on_font_chosen(self, dialog, result) -> None:
        self._file_dialog = None
        try:
            gfile = dialog.open_finish(result)
        except GLib.Error:
            return
        path_str = gfile.get_path()
        if not path_str:
            return
        self._add_font_row(Path(path_str))

    def _add_font_row(self, path: Path) -> None:
        if path in self._font_files:
            return
        self._font_files.append(path)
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
        remove_btn.connect(
            "clicked", lambda *_, p=path, r=row: self._remove_font(p, r)
        )
        row.add_suffix(remove_btn)
        self._fonts_group.add(row)
        self._font_rows[path] = row

    def _remove_font(self, path: Path, row: Adw.ActionRow) -> None:
        if path in self._font_files:
            self._font_files.remove(path)
        self._fonts_group.remove(row)
        self._font_rows.pop(path, None)

    def _on_fork(self, *_args) -> None:
        forked = dataclasses.replace(
            self._theme,
            name=_("{name} (copy)").format(name=self._theme.name),
            slug=f"{self._theme.slug}-copy",
            author="",
        )
        editor = ThemeEditor(
            self._parent_window,
            existing_theme=forked,
            on_installed=self._on_installed,
        )
        editor.present(self._parent_window)
        self.force_close()

    # ── The identifier ────────────────────────────────────────────────────────

    def _validate_slug(self, slug: str) -> bool:
        """Mark the row when *slug* cannot be used.  True when it can."""
        problem = slug_problem(slug, self._editing)
        self._slug_row.set_tooltip_text(problem)
        if not problem:
            self._slug_row.remove_css_class("error")
            if self._slug_error_icon:
                self._slug_error_icon.set_visible(False)
            return True

        self._slug_row.add_css_class("error")
        if not self._slug_error_icon:
            icon = Gtk.Image.new_from_icon_name("dialog-warning-symbolic")
            icon.add_css_class("error")
            icon.update_property(
                [Gtk.AccessibleProperty.LABEL], [_("Error: {message}").format(message=problem)]
            )
            self._slug_row.add_suffix(icon)
            self._slug_error_icon = icon
        self._slug_error_icon.set_tooltip_text(problem)
        self._slug_error_icon.set_visible(True)
        return False

    # ── Export / install ──────────────────────────────────────────────────────

    def _write_to_dir(self, dest: Path) -> None:
        """Write the theme as a package into *dest*, which must not exist."""
        base = (Path(self._editing.source_dir)
                if self._editing and self._editing.source_dir else None)
        stage_theme(dest, theme_json(self._theme), self._custom_css,
                    self._font_files, base)

    def _on_install(self, *_args) -> None:
        slug = self._theme.slug.strip()
        if not self._theme.name.strip():
            self._show_error(
                _("The theme needs a name"),
                _("Give the theme a name so it can be told apart from the others."),
            )
            return
        if not self._validate_slug(slug):
            self._slug_row.grab_focus()     # it may be scrolled out of sight
            return
        try:
            # The identifier was checked against the installed themes above,
            # so the only theme this can replace is the one being edited.
            installed = save_theme(theme_json(self._theme),
                                   self._custom_css, self._font_files,
                                   edited=self._editing)

            if self._on_installed:
                self._on_installed(installed)

            self._toast(_("Theme '{name}' installed").format(name=installed.name), 3)
            self.force_close()

        except (ValueError, OSError) as exc:
            self._show_error(_("Could not install the theme"), str(exc))

    def _on_export_zip(self, *_args) -> None:
        slug = self._theme.slug.strip() or "theme"
        dialog = Gtk.FileDialog()
        dialog.set_title(_("Export theme as zip"))
        dialog.set_initial_name(f"{slug}.zip")
        store = Gio.ListStore.new(Gtk.FileFilter)
        f = Gtk.FileFilter()
        f.set_name(_("Zip archives (*.zip)"))
        f.add_pattern("*.zip")
        store.append(f)
        dialog.set_filters(store)
        self._file_dialog = dialog
        dialog.save(self.get_root(), None, self._on_export_zip_chosen)

    def _on_export_zip_chosen(self, dialog, result) -> None:
        self._file_dialog = None
        try:
            gfile = dialog.save_finish(result)
        except GLib.Error:
            return
        path_str = gfile.get_path()
        if not path_str:
            return
        zip_path = Path(path_str)
        slug     = self._theme.slug.strip() or "theme"

        def _do():
            try:
                with tempfile.TemporaryDirectory() as tmp_root:
                    theme_dir = Path(tmp_root) / slug
                    self._write_to_dir(theme_dir)
                    write_zip(zip_path, [
                        (f, f.relative_to(tmp_root).as_posix())
                        for f in sorted(theme_dir.rglob("*")) if f.is_file()])
                GLib.idle_add(_done)
            except (OSError, ValueError) as exc:
                GLib.idle_add(_err, str(exc))

        def _done():
            self._toast(_("Exported to {name}").format(name=zip_path.name), 4)
            return GLib.SOURCE_REMOVE

        def _err(msg):
            self._show_error(_("Could not export the theme"), msg)
            return GLib.SOURCE_REMOVE

        threading.Thread(target=_do, daemon=True).start()

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _toast(self, message: str, timeout: int) -> None:
        # The window's own toast verb, not its private overlay.
        show = getattr(self._parent_window, "show_toast", None)
        if show is not None:
            show(message, timeout=timeout)

    def _show_error(self, heading: str, message: str) -> None:
        """
        An alert names what failed.

        A heading of "Error" would tell the reader only that they are
        reading an error dialog.
        """
        dialog = Adw.AlertDialog(heading=heading, body=message)
        dialog.add_response("ok", _("OK"))
        dialog.set_default_response("ok")
        dialog.present(self)

    def _on_destroy(self, *_args) -> None:
        self._preview.shut_down()
