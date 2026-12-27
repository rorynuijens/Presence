"""
theme_panel.py — The deck's own settings, in the right-hand inspector.

Everything here is a property of the document rather than of the app: the
theme, the aspect ratio and the logo, which the window writes back into the
frontmatter of any deck that pins them.  The app's own preferences —
target duration, speaking rate, convert on save — are in Preferences, and
are not repeated here; two homes for one setting is how a control ends up
lying about what it does.

The panel is ``ui/theme-panel.blp``.  The heading above it belongs to the
Inspector, the grid of themes to ``theme_chooser`` and the cheat sheet at the
bottom to ``syntax_reference``.

Signals
-------
rebuild-needed ()
logo-size-changed ()

A choice goes to the document first: see ``set_document_handler``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from collections.abc import Callable

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk

from . import syntax_reference  # noqa: F401  registers the type the .blp names
from .app_utils import (make_filter_store, picture_filter,
                        png_bytes_to_texture)
from .editor.image_files import picture_problem, refusal
from .handlers import connect, loosely
from .i18n import _
from .resources import ui_path
from .slides.themes import ASPECT_RATIOS
from .theme_chooser import ThemeChooser


@Gtk.Template(resource_path=ui_path("theme-panel"))
class ThemePanel(Gtk.Box):
    """
    Right-sidebar theme inspector panel.
    Call attach(window, converter) once after construction.
    """

    __gtype_name__ = "PresenceThemePanel"

    __gsignals__ = {
        "rebuild-needed": (GObject.SignalFlags.RUN_FIRST, None, ()),
        # The logo slider moved, and may well move again.
        "logo-size-changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    _preview_picture: Gtk.Picture   = Gtk.Template.Child("preview_picture")
    _preview_name:    Gtk.Label     = Gtk.Template.Child("preview_name")
    _theme_row:       Adw.ActionRow = Gtk.Template.Child("theme_row")
    _change_btn:      Gtk.Button    = Gtk.Template.Child("change_btn")
    _ratio_row:       Adw.ComboRow  = Gtk.Template.Child("ratio_row")
    _logo_row:        Adw.ActionRow = Gtk.Template.Child("logo_row")
    _choose_btn:      Gtk.Button    = Gtk.Template.Child("choose_btn")
    _logo_clear_btn:  Gtk.Button    = Gtk.Template.Child("logo_clear_btn")
    _logo_size_row:   Adw.ActionRow = Gtk.Template.Child("logo_size_row")
    _logo_scale:      Gtk.Scale     = Gtk.Template.Child("logo_scale")
    _logo_size_val:   Gtk.Label     = Gtk.Template.Child("logo_size_val")

    def __init__(self) -> None:
        super().__init__()

        self._thumb_cancelled: list[bool] = [False]
        # Asked first about every choice; see set_document_handler.
        self._document_takes = None
        # The theme on show, and the one last asked for: the deck's, where it
        # names one.  They differ while that one is not installed.
        self._slug = self._asked = ""
        self._converter  = None
        self._window_ref: Callable[[], Any] = lambda: None
        self._all_themes: dict = {}
        # Strong reference to any active Gtk.FileDialog — prevents GC collection
        # before the async callback fires. Cleared in each completion callback.
        self._active_file_dialog = None
        self._chooser = ThemeChooser(self._on_theme_chosen, self._on_manage_themes)

        self._ratios = list(ASPECT_RATIOS.keys())
        self._ratio_row.set_model(Gtk.StringList.new(self._ratios))

        connect(self._change_btn, "clicked", self._on_change_theme)
        connect(self._ratio_row, "notify::selected", self._on_ratio_changed)
        connect(self._choose_btn, "clicked", self._on_choose_logo)
        connect(self._logo_clear_btn, "clicked", self._on_clear_logo)
        connect(self._logo_scale, "value-changed", self._on_logo_size_changed)

        # Drag-and-drop onto the logo row as a secondary affordance.
        logo_drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        connect(logo_drop, "drop",  self._on_logo_drop)
        connect(logo_drop, "enter", self._on_logo_drop_enter)
        connect(logo_drop, "leave", self._on_logo_drop_leave)
        self._logo_row.add_controller(logo_drop)

    # ── Public API ────────────────────────────────────────────────────────────

    def attach(self, window, converter) -> None:
        """
        Bind to window and converter. Call once after construction.

        The installed themes are read when the panel is first seen: behind
        the welcome page, or closed, it has nobody to show them to.
        """
        # Not held: the window holds this panel, so neither would be let go.
        self._window_ref = loosely(window)
        self._converter = converter
        self._slug = self._asked = converter.theme
        self._sync_controls()
        connect(self, "map", self._on_map)

    @property
    def _window(self):
        return self._window_ref()

    def _on_map(self, *_args) -> None:
        if not self._all_themes:
            self.refresh_themes()

    def refresh_themes(self) -> None:
        """
        Read the installed themes again, and keep showing the same one.

        The manage page calls this too whenever the installed set changes.
        """
        if self._converter is None:
            return
        from .slides.theme_loader import load_all_themes
        self._all_themes = load_all_themes()
        if self._asked in self._all_themes:
            self._slug = self._asked
        self._chooser.show_themes(self._all_themes, self._slug)
        self._refresh_preview()

    def select_theme(self, slug: str) -> None:
        """
        Show *slug* as the current theme, without that being a choice.

        The window calls this with the theme the document will actually
        render at — its frontmatter's, where it pins one, and the app's
        default otherwise, so a deck carrying `theme: berlin` shows berlin
        here whatever this machine last chose.  One that is not installed
        is shown as soon as it is.
        """
        self._asked = slug
        if slug not in self._all_themes:
            return
        self._slug = slug
        self._refresh_preview()
        self._chooser.select(slug)

    def select_ratio(self, ratio: str) -> None:
        """Show *ratio* — the document's, where it pins one — without rebuilding."""
        if ratio in self._ratios and ratio != self._shown_ratio():
            self._ratio_row.handler_block_by_func(self._on_ratio_changed)
            self._ratio_row.set_selected(self._ratios.index(ratio))
            self._ratio_row.handler_unblock_by_func(self._on_ratio_changed)
            self._show_ratio()

    # ── Private ───────────────────────────────────────────────────────────────

    def _shown_ratio(self) -> str:
        """The ratio on show: the deck's, where it names one."""
        return self._ratios[self._ratio_row.get_selected()]

    def _show_ratio(self) -> None:
        self._chooser.set_ratio(self._shown_ratio())
        self._refresh_preview()

    def _refresh_preview(self) -> None:
        """Update the large top thumbnail and theme name label."""
        theme = self._all_themes.get(self._slug)
        if theme is None:
            return
        self._preview_name.set_label(theme.name)
        self._theme_row.set_subtitle(theme.name)
        self._thumb_cancelled[0] = True
        self._thumb_cancelled = [False]
        cancelled = self._thumb_cancelled
        picture   = self._preview_picture
        from .theme_manager_ui import _thumb_cache

        def _on_png(png_bytes, cf=cancelled):
            if cf[0]:
                return
            if png_bytes:
                texture = png_bytes_to_texture(png_bytes)
                if texture is not None:
                    picture.set_paintable(texture)

        _thumb_cache.get_async(theme, self._shown_ratio(), _on_png)

    def _on_change_theme(self, *_args) -> None:
        """Open the theme chooser."""
        self._chooser.present(self)

    def _on_manage_themes(self, *_args) -> None:
        """
        Push the manage page.

        Built fresh each time rather than kept: it lists what is installed,
        and the writer may have installed something since.
        """
        from .theme_manager_ui import build_themes_page
        parent = self._window or self.get_root()
        self._chooser.push_manage_page(
            build_themes_page(parent, self._shown_ratio(), refresher=self))

    def _sync_controls(self) -> None:
        """Sync all controls to current state without triggering handlers."""
        c = self._converter
        self.select_ratio(c.ratio)
        self._chooser.set_ratio(self._shown_ratio())
        self._update_logo_ui(c.logo_path)
        self._logo_scale.handler_block_by_func(self._on_logo_size_changed)
        self._logo_scale.set_value(c.logo_scale)
        self._logo_size_val.set_label(f"{c.logo_scale:.1f}×")
        self._logo_scale.handler_unblock_by_func(self._on_logo_size_changed)

    # ── Signal handlers ───────────────────────────────────────────────────────

    def _on_theme_chosen(self, slug: str) -> None:
        if self._converter is None:
            return
        self._slug = self._asked = slug
        self._refresh_preview()
        if not self._deck_takes("theme", slug):
            self._converter.theme = slug
            self._save_editor_prefs()
        self.emit("rebuild-needed")

    def _on_ratio_changed(self, row: Adw.ComboRow, _param) -> None:
        if self._converter is None:
            return
        ratio = self._shown_ratio()
        self._show_ratio()
        if not self._deck_takes("ratio", ratio):
            self._converter.ratio = ratio
            self._save_editor_prefs()
        self.emit("rebuild-needed")

    _LOGO_HINT = _("Choose a picture, or drop one on this row")

    def _update_logo_ui(self, path) -> None:
        """Update the logo row subtitle, tooltip and size row visibility."""
        has_logo = path is not None
        self._logo_row.set_subtitle(path.name if has_logo else _("None"))
        # The subtitle is ellipsized to one line, so the tooltip carries the
        # name in full — and the drop hint when there is nothing to name.
        self._logo_row.set_tooltip_text(
            f"{path}\n\n{self._LOGO_HINT}" if has_logo else self._LOGO_HINT
        )
        self._logo_clear_btn.set_sensitive(has_logo)
        self._logo_size_row.set_visible(has_logo)

    def _on_logo_drop(self, target, file_list, x, y) -> bool:
        """Accept a file dropped onto the logo row."""
        self._logo_row.remove_css_class("accent")
        files = file_list.get_files()
        return bool(files) and self._take_logo(files[0])

    def _take_logo(self, gfile: Gio.File) -> bool:
        """Use *gfile* as the logo, or say why it cannot be one."""
        if self._converter is None:
            return False
        path = Path(gfile.get_path() or gfile.get_basename() or "")
        problem = picture_problem(path)
        if problem:
            self._window.show_toast(refusal(problem, [path.name]), timeout=6)
            return False
        self._set_logo(path)
        return True

    def _on_logo_drop_enter(self, target, x, y) -> Gdk.DragAction:
        self._logo_row.add_css_class("accent")
        return Gdk.DragAction.COPY

    def _on_logo_drop_leave(self, target) -> None:
        self._logo_row.remove_css_class("accent")

    def _on_logo_size_changed(self, scale: Gtk.Scale) -> None:
        """Logo size multiplier: the converter draws the logo at it."""
        val = round(scale.get_value(), 1)
        self._logo_size_val.set_label(f"{val:.1f}×")
        # The slider reports steps finer than the size it is rounded to.
        if self._converter is not None and self._converter.logo_scale != val:
            # Store on converter so build_css() can read it
            self._converter.logo_scale = val
            self._save_editor_prefs()
            self.emit("logo-size-changed")

    def _on_choose_logo(self, *_args) -> None:
        if self._window is None:
            return
        dialog = Gtk.FileDialog()
        dialog.set_title(_("Choose logo image"))
        dialog.set_filters(make_filter_store(picture_filter()))
        # Keep a strong reference so the GC cannot collect the dialog before
        # the async callback fires. Cleared in _on_logo_chosen.
        self._active_file_dialog = dialog
        dialog.open(self._window, None, self._on_logo_chosen)

    def _on_logo_chosen(self, dialog, result) -> None:
        self._active_file_dialog = None
        try:
            gfile = dialog.open_finish(result)
        except GLib.Error:
            return
        self._take_logo(gfile)

    def _on_clear_logo(self, *_args) -> None:
        if self._converter is None:
            return
        self._set_logo(None)

    def set_document_handler(self, handler) -> None:
        """
        *handler(key, value)* is asked first about every "theme", "ratio" and
        "logo" the writer chooses; a logo is a path, or None when removed.
        It returns True when the document names its own and has taken the
        change; the app's own setting, which every deck that names none
        follows, is then left alone.  The window sets it, because only the
        window can write into the document.
        """
        self._document_takes = handler

    def _deck_takes(self, key: str, value) -> bool:
        return self._document_takes is not None and self._document_takes(key, value)

    def show_logo(self, path: Path | None) -> None:
        """Show *path* as the logo, without changing anything (display only)."""
        self._update_logo_ui(path)

    def _set_logo(self, path: Path | None) -> None:
        """The writer chose *path* as the logo, or removed it (None)."""
        if self._deck_takes("logo", path):
            self.emit("rebuild-needed")
            return
        if path is not None:
            try:
                from .session import persist_logo
                path = persist_logo(path)
            except OSError:
                pass
        self._converter.logo_path = path
        self._update_logo_ui(path)
        self._save_editor_prefs()
        self.emit("rebuild-needed")

    # ── Persistence ───────────────────────────────────────────────────────────

    def _save_editor_prefs(self) -> None:
        if self._converter is None or self._window is None:
            return
        from .session import save_editor_prefs
        save_editor_prefs({
            "theme":     self._converter.theme,
            "ratio":     self._converter.ratio,
            "logo":      str(self._converter.logo_path or ""),
            "logo_scale": self._converter.logo_scale,
            "font_size": self._window.editor.get_font_size(),
        })
