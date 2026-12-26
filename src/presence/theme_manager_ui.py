"""
theme_manager_ui.py — Installing, editing and removing theme packages.

Preferences holds settings; a theme library is content.  So
``build_themes_page()`` is pushed onto the theme chooser's own
``Adw.NavigationView``, and every theme action lives beside the themes.

*refresher* is anything with a ``refresh_themes()`` method — in practice the
``ThemePanel``, whose swatches have to follow an install or an uninstall.
"""

from __future__ import annotations

import hashlib
import threading
from pathlib import Path

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk

from .app_utils import png_bytes_to_texture
from .i18n import _
from .memory import release_unused
from .resources import ui_path
from .slides.colours import contrast_ratio
from .slides.files import write_file
from .slides.theme_install import (ThemeExistsError, install_theme,
                                   uninstall_theme)
from .slides.theme_loader import load_all_themes, user_themes_dir
from .slides.themes import BUILTIN_THEMES, Theme
from .theme_editor import CONTRAST_AA, ThemeEditor


# ── Thumbnail cache ───────────────────────────────────────────────────────────

class ThumbCache:
    """
    Renders and caches theme preview thumbnails as PNG files on disk.

    Both cache reads and renders are performed on background threads so the
    main thread is never blocked by disk I/O.
    """

    def __init__(self) -> None:
        self._dir = Path(GLib.get_user_cache_dir()) / "presence" / "theme-thumbs"
        self._dir.mkdir(parents=True, exist_ok=True)
        # One picture is drawn at a time.  The chooser asks for every theme
        # at once, and laying them all out side by side held a font map and
        # a document for each; it was slower than taking turns as well.
        self._render_lock = threading.Lock()
        # Pictures named after the slug alone are from before the names
        # carried a digest, and nothing will read them again.
        for stale in self._dir.glob("*.png"):
            if "." not in stale.stem:
                stale.unlink(missing_ok=True)

    def get_async(self, theme: Theme, ratio: str, callback) -> None:
        """
        Retrieve (or render) the thumbnail for *theme*.

        *callback(png_bytes: bytes | None)* is called on the main thread.
        All disk I/O — including reading a cached file — runs on a daemon
        thread.
        """
        threading.Thread(
            target=self._load_or_render,
            args=(theme, ratio, callback),
            daemon=True,
        ).start()

    def invalidate(self, slug: str) -> None:
        for cache_file in self._dir.glob(f"{slug}.*.png"):
            cache_file.unlink(missing_ok=True)

    @staticmethod
    def file_name(slug: str, css: str, ratio: str) -> str:
        """
        The cached picture's name: the theme's slug and a digest of the
        stylesheet it is drawn with and the shape it is drawn at.

        The stylesheet holds every colour and font the theme sets and its
        own theme.css, so any edit to the theme is a different name and a
        fresh picture.  A dot cannot appear in a slug, so one theme's
        pictures are never mistaken for another's.
        """
        digest = hashlib.sha256(f"own ratio\0{ratio}\0{css}".encode()).hexdigest()[:20]
        return f"{slug}.{digest}.png"

    def _load_or_render(self, theme: Theme, ratio: str, callback) -> None:
        from .slides.themes import ASPECT_RATIOS
        from .slides.css import build_css
        try:
            w, h = ASPECT_RATIOS.get(ratio, (1280, 720))
            css = build_css(theme, w, h, None)
        except Exception as exc:
            print(f"Theme thumbnail render failed for '{theme.slug}': {exc}")
            GLib.idle_add(callback, None)
            return
        cache_file = self._dir / self.file_name(theme.slug, css, ratio)
        png = self._read(cache_file)
        if png is None:
            with self._render_lock:
                # Another request may have drawn it while this one waited.
                png = self._read(cache_file)
                if png is None:
                    self._render(theme, css, cache_file, callback)
                    # After _render() returns: its locals hold the document.
                    release_unused()
                    return
        GLib.idle_add(callback, png)

    @staticmethod
    def _read(cache_file: Path) -> bytes | None:
        """The picture already on disk, or None when there is none."""
        try:
            return cache_file.read_bytes() or None
        except OSError:
            return None

    def _render(self, theme: Theme, css: str,
                cache_file: Path, callback) -> None:
        try:
            from .slides.thumbnails_render import render_thumbnails
            import weasyprint

            html = (
                f"<!DOCTYPE html><html><head><meta charset='UTF-8'>"
                f"<style>{css}</style></head><body>"
                f"<div class='slide'>"
                f"<h1>Slide heading</h1>"
                f"<h2>Subtitle or section</h2>"
                f"<ul>"
                f"<li>First bullet point with some text</li>"
                f"<li>Second bullet <strong>bold</strong></li>"
                f"<li>Third bullet <em>italic</em></li>"
                f"</ul>"
                f"</div>"
                f"</body></html>"
            )
            from .slides.sources import SourcePolicy
            from .slides.theme_loader import theme_roots
            # A theme's stylesheet may load its own fonts, and nothing else.
            only_themes = SourcePolicy(None, extra_roots=theme_roots(),
                                       local_anywhere=False)
            pdf_bytes  = weasyprint.HTML(
                string=html, url_fetcher=only_themes.fetcher(),
            ).write_pdf()
            thumbnails = render_thumbnails(pdf_bytes or b"", 1)
            if thumbnails and thumbnails[0]:
                png = thumbnails[0]
                # The theme's older pictures are out of date now.
                for old in self._dir.glob(f"{theme.slug}.*.png"):
                    if old != cache_file:
                        old.unlink(missing_ok=True)
                write_file(cache_file, png, sync=False)
                GLib.idle_add(callback, png)
                return
        except Exception as exc:
            print(f"Theme thumbnail render failed for '{theme.slug}': {exc}")
        GLib.idle_add(callback, None)


_thumb_cache = ThumbCache()


# ── The page ──────────────────────────────────────────────────────────────────

@Gtk.Template(resource_path=ui_path("themes-page"))
class ThemesPage(Adw.PreferencesPage):
    """The page itself; what its buttons do is in the functions below."""

    __gtype_name__ = "PresenceThemesPage"

    _new_btn:      Gtk.Button           = Gtk.Template.Child("new_btn")
    _install_btn:  Gtk.Button           = Gtk.Template.Child("install_btn")
    _folder_row:   Adw.ActionRow        = Gtk.Template.Child("folder_row")
    _folder_btn:   Gtk.Button           = Gtk.Template.Child("folder_btn")
    _themes_group: Adw.PreferencesGroup = Gtk.Template.Child("themes_group")

    def __init__(self, parent_window, converter, refresher) -> None:
        super().__init__()
        self._parent_window = parent_window
        self._converter     = converter
        self._refresher     = refresher
        self._folder_row.set_subtitle(str(user_themes_dir()))

        self._new_btn.connect("clicked", lambda *_args: ThemeEditor(
            parent_window,
            on_installed=lambda t: _on_installed(t, self, converter),
        ).present(parent_window))
        self._install_btn.connect(
            "clicked", lambda *_args: _on_install(parent_window, self, converter))
        self._folder_btn.connect(
            "clicked", lambda *_args: _open_themes_folder(parent_window))


def build_themes_page(parent_window, converter,
                      refresher=None) -> Adw.PreferencesPage:
    """
    Build the "Manage themes" page.

    *refresher* is told (``refresh_themes()``) whenever the installed set
    changes, so the chooser's swatches follow.
    """
    page = ThemesPage(parent_window, converter, refresher)
    _populate_themes(page._themes_group, parent_window, converter, refresher)
    return page


# ── Theme list population ─────────────────────────────────────────────────────

def _populate_themes(group: Adw.PreferencesGroup, parent_window,
                     converter, refresher=None) -> None:
    for row in getattr(group, "_presence_rows", []):
        group.remove(row)
    group._presence_rows = []

    all_themes = load_all_themes()
    for slug, theme in sorted(all_themes.items()):
        row = ThemeRow(theme, parent_window, converter, group,
                       is_builtin=(slug in BUILTIN_THEMES),
                       refresher=refresher)
        group.add(row)
        group._presence_rows.append(row)


@Gtk.Template(resource_path=ui_path("theme-row"))
class ThemeRow(Adw.ExpanderRow):
    """One installed theme: its picture, its description and its actions."""

    __gtype_name__ = "PresenceThemeRow"

    _warning_icon:    Gtk.Image     = Gtk.Template.Child("warning_icon")
    _warning_row:     Adw.ActionRow = Gtk.Template.Child("warning_row")
    _stack:           Gtk.Stack     = Gtk.Template.Child("stack")
    _spinner:         Gtk.Spinner   = Gtk.Template.Child("spinner")
    _thumb:           Gtk.Picture   = Gtk.Template.Child("thumb")
    _description_row: Adw.ActionRow = Gtk.Template.Child("description_row")
    _actions_row:     Adw.ActionRow = Gtk.Template.Child("actions_row")
    _edit_btn:        Gtk.Button    = Gtk.Template.Child("edit_btn")
    _uninstall_btn:   Gtk.Button    = Gtk.Template.Child("uninstall_btn")

    def __init__(self, theme: Theme, parent_window, converter,
                 group: Adw.PreferencesGroup, is_builtin: bool,
                 refresher=None) -> None:
        super().__init__()
        self.set_title(theme.name)
        self.set_subtitle(_("{author}  ·  v{version}").format(
            author=theme.author, version=theme.version))
        self._warn_about_contrast(theme)
        _thumb_cache.get_async(theme, converter.ratio, self._on_thumb)

        if theme.description:
            self._description_row.set_title(theme.description)
        else:
            self.remove(self._description_row)

        if is_builtin:
            self.remove(self._actions_row)
            return
        self._edit_btn.connect("clicked", lambda *_args: ThemeEditor(
            parent_window,
            existing_theme=theme,
            on_installed=lambda _theme: _after_change(
                group, parent_window, converter, refresher),
        ).present(parent_window))
        self._uninstall_btn.connect("clicked", lambda btn: _on_uninstall(
            theme.slug, btn.get_root() or parent_window, group, converter,
            refresher))

    def _warn_about_contrast(self, theme: Theme) -> None:
        """
        Say so on the row when the theme's accent cannot be read.

        The accent is h1-h3, `strong`, `a` and the table header fill, so
        below the bar it is body text nobody at the back of the room can
        read.  The ratio comes from slides/colours.py and the bar from the
        editor, so the two cannot disagree.
        """
        try:
            ratio = contrast_ratio(theme.accent, theme.bg)
        except Exception:
            ratio = None
        if ratio is None or ratio >= CONTRAST_AA:
            self.remove(self._warning_row)
            return
        warning = _(
            "Headings, bold text and links sit at {ratio:.1f}:1 on this "
            "theme's background — below the {minimum}:1 minimum."
        ).format(ratio=ratio, minimum=CONTRAST_AA)
        self._warning_icon.set_tooltip_text(warning)
        self._warning_icon.update_property(
            [Gtk.AccessibleProperty.LABEL],
            [_("Low contrast: {warning}").format(warning=warning)])
        self.add_prefix(self._warning_icon)
        self._warning_row.set_subtitle(warning)

    def _on_thumb(self, png_bytes: bytes | None) -> None:
        texture = png_bytes_to_texture(png_bytes) if png_bytes else None
        if texture is not None:
            self._thumb.set_paintable(texture)
        self._spinner.stop()
        self._stack.set_visible_child_name("thumb")


# ── Actions ───────────────────────────────────────────────────────────────────

def _on_install(parent_window, page, converter) -> None:
    from .app_utils import make_file_filter, make_filter_store
    dialog = Gtk.FileDialog()
    dialog.set_title(_("Choose theme package"))
    dialog.set_filters(make_filter_store(
        make_file_filter(_("Theme packages (folder or .zip)"), "*.zip")
    ))
    # Store on page to prevent GC from collecting the dialog before the
    # async callback fires. Cleared in _on_install_response.
    page._active_file_dialog = dialog
    dialog.open(parent_window, None,
                lambda d, r: _on_install_response(d, r, page, converter))


def _on_install_response(dialog, result, page, converter) -> None:
    page._active_file_dialog = None
    try:
        gfile = dialog.open_finish(result)
    except GLib.Error:
        return

    path_str = gfile.get_path()
    if not path_str:
        return
    source = Path(path_str)

    _install_in_background(source, page, converter, replace=False)


def _install_in_background(source: Path, page, converter,
                           replace: bool) -> None:
    """Install *source* on a thread, and come back to ask if it replaces one."""
    def _do_install():
        try:
            t = install_theme(source, replace=replace)
            GLib.idle_add(_on_installed, t, page, converter)
        except ThemeExistsError as exc:
            GLib.idle_add(_ask_replace, exc, source, page, converter)
        except (ValueError, OSError) as exc:
            # Use the settings dialog as parent if it is still open;
            # fall back to the main window if it has been closed.
            parent = page._parent_window
            GLib.idle_add(_show_error, _("Failed to install theme"),
                          str(exc), parent)

    threading.Thread(target=_do_install, daemon=True).start()


def _ask_replace(exc: ThemeExistsError, source: Path, page,
                 converter) -> bool:
    """Ask before a new theme replaces an installed one of the same name."""
    dialog = Adw.AlertDialog(
        heading=_("Replace “{name}”?").format(name=exc.name),
        body=(_("A theme with the same name is already installed. "
              "Replacing it changes every deck that uses it.")),
    )
    dialog.add_response("cancel",  _("Cancel"))
    dialog.add_response("replace", _("Replace"))
    dialog.set_response_appearance("replace",
                                   Adw.ResponseAppearance.DESTRUCTIVE)
    dialog.set_default_response("cancel")
    dialog.set_close_response("cancel")

    def _on_response(_dlg, response):
        if response == "replace":
            _install_in_background(source, page, converter, replace=True)

    dialog.connect("response", _on_response)
    dialog.present(page._parent_window)
    return GLib.SOURCE_REMOVE


def _after_change(group, parent_window, converter, refresher) -> None:
    """Put the list and whatever displays themes elsewhere back in step."""
    _populate_themes(group, parent_window, converter, refresher)
    if refresher is not None:
        refresher.refresh_themes()


def _on_installed(theme: Theme, page, converter) -> bool:
    _after_change(page._themes_group, page._parent_window, converter,
                  page._refresher)
    # Show a toast via the window's toast overlay
    toast = Adw.Toast(title=_("Theme '{name}' installed").format(name=theme.name))
    toast.set_timeout(3)
    w = page._parent_window
    if hasattr(w, "_toast_overlay"):
        w._toast_overlay.add_toast(toast)
    return GLib.SOURCE_REMOVE


def _show_error(heading: str, message: str, parent_window) -> bool:
    """An alert names what failed rather than heading itself "Error"."""
    dialog = Adw.AlertDialog(
        heading=heading,
        body=message,
    )
    dialog.add_response("ok", _("OK"))
    dialog.set_default_response("ok")
    dialog.present(parent_window)
    return GLib.SOURCE_REMOVE


def _on_uninstall(slug: str, parent_window, group, converter,
                  refresher=None) -> None:
    # Look up the display name for the confirmation dialog so users see
    # the friendly name ("My Dark Theme") rather than the slug ("my-dark-theme").
    all_themes = load_all_themes()
    display_name = all_themes[slug].name if slug in all_themes else slug

    dialog = Adw.AlertDialog(
        heading=_("Uninstall theme?"),
        body=_("'{display_name}' will be removed from your themes folder.").format(
            display_name=display_name),
    )
    dialog.add_response("cancel", _("Cancel"))
    dialog.add_response("remove", _("Uninstall"))
    dialog.set_response_appearance("remove", Adw.ResponseAppearance.DESTRUCTIVE)
    dialog.set_default_response("cancel")
    dialog.set_close_response("cancel")

    def _on_response(dlg, response):
        if response == "remove":
            try:
                _thumb_cache.invalidate(slug)
                uninstall_theme(slug)
                # The list this row is in, and the swatches elsewhere.
                _after_change(group, parent_window, converter, refresher)
            except (ValueError, OSError) as exc:
                _show_error(_("Could not uninstall the theme"), str(exc),
                            parent_window)

    dialog.connect("response", _on_response)
    dialog.present(parent_window)


def _open_themes_folder(parent_window) -> None:
    folder = user_themes_dir()
    launcher = Gtk.FileLauncher.new(
        Gio.File.new_for_path(str(folder))
    )
    launcher.launch(parent_window, None, None)
