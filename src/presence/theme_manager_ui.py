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
import logging
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk

from .app_utils import make_file_filter, png_bytes_to_texture
from .file_dialogs import ask_for_file
from .handlers import connect, connect_call, loosely
from .i18n import _
from .resources import ui_path
from .slides.colours import contrast_ratio
from .slides.files import write_file
from .slides.live import LiveProcess
from .slides.theme_install import (ThemeExistsError, install_theme,
                                   uninstall_theme)
from .slides.theme_loader import load_all_themes, user_themes_dir
from .slides.theme_sample import CONTENT, draw_sample, sample_css
from .slides.themes import BUILTIN_THEMES, Theme
from .slides.worker import TookTooLong
from .theme_editor import CONTRAST_AA, ThemeEditor

log = logging.getLogger(__name__)


# ── Thumbnail cache ───────────────────────────────────────────────────────────

class ThumbCache:
    """
    Renders and caches theme preview thumbnails as PNG files on disk.

    Both cache reads and renders are performed on background threads so the
    main thread is never blocked by disk I/O.
    """

    #: Wide enough for the inspector's picture on a 2x display.
    WIDTH = 640

    def __init__(self) -> None:
        self._dir = Path(GLib.get_user_cache_dir()) / "presence" / "theme-thumbs"
        self._dir.mkdir(parents=True, exist_ok=True)
        # One picture is drawn at a time, all in one process.  The chooser asks
        # for every theme at once.  The process is ended after the last, and
        # its memory goes with it.
        self._render_lock = threading.Lock()
        self._live = LiveProcess()
        self._waiting = 0               # how many want a turn, or have it
        self._count_lock = threading.Lock()
        # The pictures that took too long.  Each kept the others waiting, so
        # it is not tried again until its theme changes or the app restarts.
        self._too_slow: set[str] = set()
        # Names from before 1.19 have no shape in them, and nothing will read
        # those pictures again.
        for stale in self._dir.glob("*.png"):
            if stale.stem.count(".") != 2:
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
        The cached picture's name: the theme's slug, the shape it is drawn
        at, and a digest of the stylesheet it is drawn with.

        The stylesheet holds every colour and font the theme sets and its
        own theme.css, so any edit to the theme is a different name and a
        fresh picture.  A dot cannot appear in a slug, so one theme's
        pictures are never mistaken for another's.
        """
        digest = hashlib.sha256(f"sample\0{css}".encode()).hexdigest()[:20]
        return f"{slug}.{ratio.replace(':', 'x')}.{digest}.png"

    def _load_or_render(self, theme: Theme, ratio: str, callback) -> None:
        try:
            css = sample_css(theme, ratio)
        except Exception as exc:
            log.warning("Could not style the picture of '%s': %s", theme.slug, exc)
            GLib.idle_add(callback, None)
            return
        cache_file = self._dir / self.file_name(theme.slug, css, ratio)
        png = self._read(cache_file)
        if png is None:
            with self._turn():
                # Another request may have drawn it while this one waited.
                png = (self._read(cache_file)
                       or self._render(css, ratio, cache_file))
        GLib.idle_add(callback, png)

    @contextmanager
    def _turn(self) -> Iterator[None]:
        """Wait for a turn to draw.  The last one out ends the process."""
        with self._count_lock:
            self._waiting += 1
        try:
            with self._render_lock:
                yield
        finally:
            with self._count_lock:
                self._waiting -= 1
                if not self._waiting:
                    self._live.forget()

    @staticmethod
    def _read(cache_file: Path) -> bytes | None:
        """The picture already on disk, or None when there is none."""
        try:
            return cache_file.read_bytes() or None
        except OSError:
            return None

    def _render(self, css: str, ratio: str, cache_file: Path) -> bytes | None:
        """Draw the picture and keep it.  None if that fails."""
        if cache_file.name in self._too_slow:
            return None
        png = None
        try:
            png = draw_sample(css, ratio, CONTENT, self.WIDTH, self._live)
            # The theme's older pictures of this shape are out of date now.
            kin = cache_file.name.rsplit(".", 2)[0]
            for old in self._dir.glob(f"{kin}.*.png"):
                if old != cache_file:
                    old.unlink(missing_ok=True)
            write_file(cache_file, png, sync=False)
        except Exception as exc:
            if isinstance(exc, TookTooLong):
                self._too_slow.add(cache_file.name)
            log.warning("Could not draw or keep the theme picture %s: %s",
                        cache_file.name, exc)
        return png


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

    def __init__(self, parent_window, ratio: str, refresher) -> None:
        super().__init__()
        # Not held: this page is inside the one and opened by the other.
        self._window_ref    = loosely(parent_window)
        self._refresher_ref = loosely(refresher)
        self._ratio         = ratio
        self._folder_row.set_subtitle(str(user_themes_dir()))

        connect_call(self._new_btn, "clicked", self._new_theme)
        connect_call(self._install_btn, "clicked", self._install)
        connect_call(self._folder_btn, "clicked", self._open_folder)

    @property
    def _parent_window(self):
        return self._window_ref()

    @property
    def _refresher(self):
        return self._refresher_ref()

    def _new_theme(self) -> None:
        ThemeEditor(self._parent_window,
                    on_installed=lambda t: _on_installed(t, self),
                    ).present(self._parent_window)

    def _install(self) -> None:
        _on_install(self._parent_window, self)

    def _open_folder(self) -> None:
        _open_themes_folder(self._parent_window)


def build_themes_page(parent_window, ratio: str,
                      refresher=None) -> Adw.PreferencesPage:
    """
    Build the "Manage themes" page.

    *ratio* is the shape the themes are shown at.  *refresher* is told
    (``refresh_themes()``) whenever the installed set changes, so the
    chooser's cards follow.
    """
    page = ThemesPage(parent_window, ratio, refresher)
    _populate_themes(page._themes_group, parent_window, ratio, refresher)
    return page


# ── Theme list population ─────────────────────────────────────────────────────

def _populate_themes(group: Adw.PreferencesGroup, parent_window,
                     ratio: str, refresher=None) -> None:
    for row in getattr(group, "_presence_rows", []):
        group.remove(row)
    group._presence_rows = []

    all_themes = load_all_themes()
    for slug, theme in sorted(all_themes.items()):
        row = ThemeRow(theme, parent_window, ratio, group,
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

    def __init__(self, theme: Theme, parent_window, ratio: str,
                 group: Adw.PreferencesGroup, is_builtin: bool,
                 refresher=None) -> None:
        super().__init__()
        self.set_title(theme.name)
        self.set_subtitle(_("{author}  ·  v{version}").format(
            author=theme.author, version=theme.version))
        self._warn_about_contrast(theme)
        # Drawn when the row is first opened: most never are.
        self._draw: Callable[[], None] | None = lambda: _thumb_cache.get_async(
            theme, ratio, self._on_thumb)
        connect(self, "notify::expanded", self._on_expanded)

        if theme.description:
            self._description_row.set_title(theme.description)
        else:
            self.remove(self._description_row)

        if is_builtin:
            self.remove(self._actions_row)
            return
        self._theme = theme
        self._ratio = ratio
        # None of them is held, because each of them holds this row.
        self._list, self._window, self._refresher = map(
            loosely, (group, parent_window, refresher))
        connect_call(self._edit_btn, "clicked", self._edit)
        connect_call(self._uninstall_btn, "clicked", self._uninstall)

    def _edit(self) -> None:
        group, window, refresher = self._list(), self._window(), self._refresher()
        ThemeEditor(window, existing_theme=self._theme,
                    on_installed=lambda _theme: _after_change(
                        group, window, self._ratio, refresher),
                    ).present(window)

    def _uninstall(self) -> None:
        _on_uninstall(self._theme.slug, self.get_root() or self._window(),
                      self._list(), self._ratio, self._refresher())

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

    def _on_expanded(self, *_args) -> None:
        if self._draw is not None and self.get_expanded():
            draw, self._draw = self._draw, None
            draw()

    def _on_thumb(self, png_bytes: bytes | None) -> None:
        texture = png_bytes_to_texture(png_bytes) if png_bytes else None
        if texture is not None:
            self._thumb.set_paintable(texture)
        self._spinner.stop()
        self._stack.set_visible_child_name("thumb")


# ── Actions ───────────────────────────────────────────────────────────────────

def _on_install(parent_window, page) -> None:
    ask_for_file(
        parent_window, _("Choose theme package"),
        [make_file_filter(_("Theme packages (folder or .zip)"), "*.zip")],
        lambda source: _install_in_background(source, page, replace=False))


def _install_in_background(source: Path, page, replace: bool) -> None:
    """Install *source* on a thread, and come back to ask if it replaces one."""
    def _do_install():
        try:
            t = install_theme(source, replace=replace)
            GLib.idle_add(_on_installed, t, page)
        except ThemeExistsError as exc:
            GLib.idle_add(_ask_replace, exc, source, page)
        except (ValueError, OSError) as exc:
            # Use the settings dialog as parent if it is still open;
            # fall back to the main window if it has been closed.
            parent = page._parent_window
            GLib.idle_add(_show_error, _("Failed to install theme"),
                          str(exc), parent)

    threading.Thread(target=_do_install, daemon=True).start()


def _ask_replace(exc: ThemeExistsError, source: Path, page) -> bool:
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
            _install_in_background(source, page, replace=True)

    dialog.connect("response", _on_response)
    dialog.present(page._parent_window)
    return GLib.SOURCE_REMOVE


def _after_change(group, parent_window, ratio: str, refresher) -> None:
    """Put the list and whatever displays themes elsewhere back in step."""
    _populate_themes(group, parent_window, ratio, refresher)
    if refresher is not None:
        refresher.refresh_themes()


def _on_installed(theme: Theme, page) -> bool:
    _after_change(page._themes_group, page._parent_window, page._ratio,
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


def _on_uninstall(slug: str, parent_window, group, ratio: str,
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
                _after_change(group, parent_window, ratio, refresher)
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
