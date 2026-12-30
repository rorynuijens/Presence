"""
theme_manager_ui.py — Installing, editing and removing theme packages.

Preferences holds settings; a theme library is content.  So
``ThemesPage`` is pushed onto the theme chooser's own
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
from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from .app_utils import make_file_filter, png_bytes_to_texture
from .document_questions import (ask_replace_theme, ask_uninstall_theme,
                                 say_failed)
from .file_dialogs import ask_for_file, ask_for_folder
from .handlers import connect, connect_call, loosely
from .i18n import _, said
from .resources import ui_path
from .slides.colours import contrast_ratio
from .slides.files import write_file
from .slides.live import LiveProcess
from .slides.theme_install import (ThemeExistsError, install_theme,
                                   uninstall_theme)
from .slides.theme_loader import (comes_with_presence, load_all_themes,
                                  user_themes_dir)
from .slides.theme_sample import CONTENT, draw_sample, sample_css
from .slides.themes import Theme
from .slides.worker import TookTooLong
from .theme_editor import (CONTRAST_AA, ThemeEditor, ThemeEditorHost,
                           copy_of)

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

# One package is installed at a time: each looks for a free folder first.
_installing = threading.Lock()


@Gtk.Template(resource_path=ui_path("themes-page"))
class ThemesPage(Adw.PreferencesPage):
    """Every installed theme, and what can be done with them."""

    __gtype_name__ = "PresenceThemesPage"

    _new_btn:      Gtk.Button           = Gtk.Template.Child("new_btn")
    _from_folder_btn: Gtk.Button        = Gtk.Template.Child("from_folder_btn")
    _from_zip_btn: Gtk.Button           = Gtk.Template.Child("from_zip_btn")
    _folder_row:   Adw.ActionRow        = Gtk.Template.Child("folder_row")
    _folder_btn:   Gtk.Button           = Gtk.Template.Child("folder_btn")
    _themes_group: Adw.PreferencesGroup = Gtk.Template.Child("themes_group")

    def __init__(self, parent_window: ThemeEditorHost, ratio: str,
                 refresher=None) -> None:
        super().__init__()
        # Not held: this page is inside the one and opened by the other.
        self._window_ref    = loosely(parent_window)
        self._refresher_ref = loosely(refresher)
        self._ratio         = ratio
        self._rows: list[ThemeRow] = []
        self._folder_row.set_subtitle(str(user_themes_dir()))
        self._list_themes()

        connect_call(self._new_btn, "clicked", self._new_theme)
        connect_call(self._from_folder_btn, "clicked", self._choose_folder)
        connect_call(self._from_zip_btn, "clicked", self._choose_zip)
        connect_call(self._folder_btn, "clicked", self._open_folder)
        drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        connect(drop, "drop", self._on_drop)
        self.add_controller(drop)

    @property
    def _parent_window(self):
        return self._window_ref()

    def _over(self) -> Gtk.Widget:
        """What a question goes over: this page, or the window once it is gone."""
        return self if self.get_root() is not None else self._parent_window

    # ── The list ──────────────────────────────────────────────────────────────

    def _list_themes(self) -> None:
        for row in self._rows:
            self._themes_group.remove(row)
        self._rows = [ThemeRow(theme, self, self._ratio,
                               is_builtin=comes_with_presence(theme))
                      for _slug, theme in sorted(load_all_themes().items())]
        for row in self._rows:
            self._themes_group.add(row)

    def _changed(self, *_args) -> None:
        """Put the list and whatever displays themes elsewhere back in step."""
        self._list_themes()
        refresher = self._refresher_ref()
        if refresher is not None:
            refresher.refresh_themes()

    # ── Making and editing ────────────────────────────────────────────────────

    def _new_theme(self) -> None:
        self._open_editor()

    def copy(self, theme: Theme) -> None:
        """Open the editor on a copy, which is a theme once it is saved."""
        self._open_editor(copy_of(theme), copy=True)

    def edit(self, theme: Theme) -> None:
        self._open_editor(theme)

    def _open_editor(self, theme: Theme | None = None, copy: bool = False) -> None:
        window = self._parent_window
        try:
            editor = ThemeEditor(window, existing_theme=theme, copy=copy,
                                 on_installed=self._changed)
        except (ValueError, OSError) as exc:
            # Opened without its stylesheet, saving it would delete that.
            say_failed(self._over(), _("Could not open the theme"), said(exc))
            return
        editor.present(window)

    # ── Installing ────────────────────────────────────────────────────────────

    def _choose_folder(self) -> None:
        ask_for_folder(self._parent_window, _("Choose theme folder"), self.install)

    def _choose_zip(self) -> None:
        ask_for_file(self._parent_window, _("Choose theme package"),
                     [make_file_filter(_("Theme packages (*.zip)"), "*.zip")],
                     self.install)

    def _on_drop(self, _target, dropped: Gdk.FileList, _x, _y) -> bool:
        files = dropped.get_files()
        for file in files:
            # One without a path is named, by the message that it cannot be read.
            self.install(Path(file.get_path() or file.get_basename() or ""))
        return bool(files)

    def install(self, source: Path, replace: bool = False) -> None:
        """Install the folder or zip *source* on a thread; ask if it replaces one."""
        def work() -> None:
            try:
                with _installing:
                    theme = install_theme(source, replace=replace)
            except ThemeExistsError as exc:
                GLib.idle_add(self._ask_replace, exc.name, source)
            except (ValueError, OSError) as exc:
                GLib.idle_add(self._say_not_installed, said(exc))
            else:
                GLib.idle_add(self._installed, theme)

        threading.Thread(target=work, daemon=True).start()

    def _ask_replace(self, name: str, source: Path) -> None:
        ask_replace_theme(self._over(), name,
                          lambda: self.install(source, replace=True))

    def _say_not_installed(self, reason: str) -> None:
        say_failed(self._over(), _("Could not install the theme"), reason)

    def _installed(self, theme: Theme) -> None:
        self._changed()
        self._parent_window.show_toast(
            _("Theme “{name}” installed").format(name=theme.name))

    # ── Removing ──────────────────────────────────────────────────────────────

    def uninstall(self, theme: Theme) -> None:
        """Ask first, and name the theme as the list does."""
        ask_uninstall_theme(self._over(), theme.name,
                            lambda: self._uninstall(theme.slug))

    def _uninstall(self, slug: str) -> None:
        try:
            uninstall_theme(slug)
        except (ValueError, OSError) as exc:
            say_failed(self._over(), _("Could not uninstall the theme"), said(exc))
            return
        _thumb_cache.invalidate(slug)
        self._changed()

    def _open_folder(self) -> None:
        folder = Gio.File.new_for_path(str(user_themes_dir()))
        Gtk.FileLauncher.new(folder).launch(self._parent_window, None, None)


# ── A theme in the list ───────────────────────────────────────────────────────

@Gtk.Template(resource_path=ui_path("theme-row"))
class ThemeRow(Adw.ExpanderRow):
    """One installed theme: its picture, its description and its actions."""

    __gtype_name__ = "PresenceThemeRow"

    _warning_icon:    Gtk.Image     = Gtk.Template.Child("warning_icon")
    _warning_row:     Adw.ActionRow = Gtk.Template.Child("warning_row")
    _stack:           Gtk.Stack     = Gtk.Template.Child("stack")
    _thumb:           Gtk.Picture   = Gtk.Template.Child("thumb")
    _description_row: Adw.ActionRow = Gtk.Template.Child("description_row")
    _actions_row:     Adw.ActionRow = Gtk.Template.Child("actions_row")
    _copy_btn:        Gtk.Button    = Gtk.Template.Child("copy_btn")
    _edit_btn:        Gtk.Button    = Gtk.Template.Child("edit_btn")
    _uninstall_btn:   Gtk.Button    = Gtk.Template.Child("uninstall_btn")

    def __init__(self, theme: Theme, page: ThemesPage, ratio: str,
                 is_builtin: bool) -> None:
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
            self._edit_btn.set_visible(False)
            self._uninstall_btn.set_visible(False)
        else:
            self._copy_btn.set_visible(False)
        connect_call(self._copy_btn, "clicked", page.copy, theme)
        connect_call(self._edit_btn, "clicked", page.edit, theme)
        connect_call(self._uninstall_btn, "clicked", page.uninstall, theme)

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
        self._stack.set_visible_child_name("thumb")
