"""
theme_manager_ui.py — Installing, editing and removing theme packages.

This page used to be the third page of Preferences.  Preferences holds
settings; a theme library is content, and the project had already moved
theme *selection* out of here for exactly that reason — leaving the odd
split where you chose a theme in the inspector and made one two dialogs
away, under Settings.  ``build_themes_page()`` is now pushed onto the theme
chooser's own ``Adw.NavigationView``, so every theme action lives beside the
themes.

*refresher* is anything with a ``refresh_themes()`` method — in practice the
``ThemePanel``, whose swatches have to follow an install or an uninstall.
"""

import hashlib
import threading
from pathlib import Path

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw, GLib, GdkPixbuf, Gdk, Gio

from .i18n import _
from .slides.theme_loader import (load_all_themes, install_theme,
                                        uninstall_theme, user_themes_dir,
                                        ThemeExistsError)
from .slides.themes import BUILTIN_THEMES, Theme

from .memory import release_unused
from .slides.colours import contrast_ratio as _contrast_ratio
from .theme_editor import ThemeEditor, CONTRAST_AA

# ── Thumbnail cache ───────────────────────────────────────────────────────────

class ThumbCache:
    """
    Renders and caches theme preview thumbnails as PNG files on disk.

    Both cache reads and renders are performed on background threads so the
    main thread is never blocked by disk I/O (fixes #63).
    """

    def __init__(self) -> None:
        from gi.repository import GLib as _GLib
        self._dir = Path(_GLib.get_user_cache_dir()) / "presence" / "theme-thumbs"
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
        thread (fixes #63).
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
        digest = hashlib.sha256(f"{ratio}\0{css}".encode()).hexdigest()[:20]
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
            thumbnails = render_thumbnails(pdf_bytes, 1)
            if thumbnails and thumbnails[0]:
                png = thumbnails[0]
                # The theme's older pictures are out of date now.
                for old in self._dir.glob(f"{theme.slug}.*.png"):
                    if old != cache_file:
                        old.unlink(missing_ok=True)
                cache_file.write_bytes(png)
                GLib.idle_add(callback, png)
                return
        except Exception as exc:
            print(f"Theme thumbnail render failed for '{theme.slug}': {exc}")
        GLib.idle_add(callback, None)


_thumb_cache = ThumbCache()


# ── Public builder ────────────────────────────────────────────────────────────

def build_themes_page(parent_window, converter,
                      refresher=None) -> Adw.PreferencesPage:
    """
    Build the "Manage themes" page.

    This page handles installing, uninstalling and locating theme packages.
    Theme *selection* is the job of the chooser that pushes this page — there
    is no "Use this theme" button here, to avoid the split-controls
    anti-pattern.

    *refresher* is told (``refresh_themes()``) whenever the installed set
    changes, so the chooser's swatches follow.
    """
    page = Adw.PreferencesPage()
    page.set_title(_("Manage themes"))
    page.set_icon_name("preferences-desktop-appearance-symbolic")

    # ── Install group ─────────────────────────────────────────────────────────
    install_group = Adw.PreferencesGroup(title=_("Install a theme"))
    install_group.set_description(
        _("Themes are folders or .zip files containing a theme.json file")
    )

    new_theme_row = Adw.ActionRow(
        title=_("Create new theme"),
        subtitle=_("Design a theme with the visual editor"),
    )
    new_theme_btn = Gtk.Button(label=_("New theme…"))
    new_theme_btn.add_css_class("flat")
    new_theme_btn.set_valign(Gtk.Align.CENTER)
    new_theme_btn.connect(
        "clicked",
        lambda *_: ThemeEditor(
            parent_window,
            on_installed=lambda t: _on_installed(t, page, converter),
        ).present(parent_window),
    )
    new_theme_row.add_suffix(new_theme_btn)
    install_group.add(new_theme_row)

    install_row = Adw.ActionRow(
        title=_("Install from file"),
        subtitle=_("Choose a .zip or folder"),
    )
    install_btn = Gtk.Button(label=_("Install…"))
    install_btn.add_css_class("flat")
    install_btn.set_valign(Gtk.Align.CENTER)
    install_btn.connect("clicked", lambda *_: _on_install(parent_window,
                                                           page, converter))
    install_row.add_suffix(install_btn)
    install_group.add(install_row)

    folder_row = Adw.ActionRow(
        title=_("Open themes folder"),
        subtitle=str(user_themes_dir()),
    )
    folder_btn = Gtk.Button()
    folder_btn.set_child(
        Gtk.Image.new_from_icon_name("folder-open-symbolic")
    )
    folder_btn.update_property(
        [Gtk.AccessibleProperty.LABEL], [_("Open themes folder")]
    )
    folder_btn.add_css_class("flat")
    folder_btn.set_valign(Gtk.Align.CENTER)
    folder_btn.connect("clicked", lambda *_: _open_themes_folder(parent_window))
    folder_row.add_suffix(folder_btn)
    install_group.add(folder_row)

    page.add(install_group)

    # ── Installed themes list ─────────────────────────────────────────────────
    themes_group = Adw.PreferencesGroup(title=_("Installed themes"))
    themes_group.set_description(_("Built-in themes cannot be removed"))
    themes_group._presence_rows = []
    page.add(themes_group)

    _populate_themes(themes_group, parent_window, converter, refresher)

    page._themes_group  = themes_group
    page._parent_window = parent_window
    page._converter     = converter
    page._refresher     = refresher

    return page


# ── Theme list population ─────────────────────────────────────────────────────

def _populate_themes(group: Adw.PreferencesGroup, parent_window,
                     converter, refresher=None) -> None:
    for row in getattr(group, "_presence_rows", []):
        group.remove(row)
    group._presence_rows = []

    all_themes = load_all_themes()
    for slug, theme in sorted(all_themes.items()):
        row = _build_theme_row(theme, parent_window, converter, group,
                               is_builtin=(slug in BUILTIN_THEMES),
                               refresher=refresher)
        group.add(row)
        group._presence_rows.append(row)


def _build_theme_row(theme: Theme, parent_window, converter,
                     group: Adw.PreferencesGroup,
                     is_builtin: bool, refresher=None) -> Adw.ExpanderRow:
    row = Adw.ExpanderRow(
        title=theme.name,
        subtitle=_("{author}  ·  v{version}").format(author=theme.author, version=theme.version),
    )

    # A theme whose accent cannot be read says so on its own row.  The
    # accent is h1-h3, `strong`, `a` and the table header fill, so below the
    # bar it is body text nobody at the back of the room can read — and the
    # only place that was visible before was the editor, which you have to
    # open the theme to reach.  The ratio comes from slides/colours.py and
    # the bar from the editor, so the two cannot disagree.
    try:
        ratio = _contrast_ratio(theme.accent, theme.bg)
    except Exception:
        ratio = None
    if ratio is not None and ratio < CONTRAST_AA:
        warning = _(
            "Headings, bold text and links sit at {ratio:.1f}:1 on this "
            "theme's background — below the {minimum}:1 minimum."
        ).format(ratio=ratio, minimum=CONTRAST_AA)
        icon = Gtk.Image.new_from_icon_name("dialog-warning-symbolic")
        icon.add_css_class("warning")
        icon.set_tooltip_text(warning)
        icon.update_property(
            [Gtk.AccessibleProperty.LABEL], [_("Low contrast: {warning}").format(warning=warning)]
        )
        row.add_prefix(icon)

        warn_row = Adw.ActionRow(title=_("Low contrast"), subtitle=warning)
        warn_row.add_css_class("warning")
        warn_row.set_activatable(False)
        row.add_row(warn_row)

    thumb = Gtk.Picture()
    thumb.set_size_request(213, 120)
    thumb.set_content_fit(Gtk.ContentFit.CONTAIN)
    thumb.set_margin_top(8)
    thumb.set_margin_bottom(8)
    thumb.set_valign(Gtk.Align.CENTER)

    spinner = Gtk.Spinner()
    spinner.start()
    spinner.set_size_request(32, 32)
    spinner.set_valign(Gtk.Align.CENTER)
    spinner.set_halign(Gtk.Align.CENTER)

    stack = Gtk.Stack()
    stack.add_named(spinner, "spinner")
    stack.add_named(thumb,   "thumb")
    stack.set_visible_child_name("spinner")
    stack.set_margin_start(12)
    stack.set_margin_end(12)

    thumb_row = Adw.ActionRow(title=_("Preview"))
    thumb_row.add_suffix(stack)

    def _on_thumb(png_bytes):
        if png_bytes:
            try:
                loader = GdkPixbuf.PixbufLoader.new_with_type("png")
                loader.write(png_bytes)
                loader.close()
                texture = Gdk.Texture.new_for_pixbuf(loader.get_pixbuf())
                thumb.set_paintable(texture)
                stack.set_visible_child_name("thumb")
            except Exception:
                pass
        spinner.stop()
        stack.set_visible_child_name("thumb")

    _thumb_cache.get_async(theme, converter.ratio, _on_thumb)
    row.add_row(thumb_row)

    if theme.description:
        desc_row = Adw.ActionRow(title=theme.description)
        desc_row.set_sensitive(False)
        row.add_row(desc_row)

    # "Use this theme" removed — theme selection lives in the Slides tab to
    # avoid the split-controls anti-pattern.  This page only manages packages.
    if not is_builtin:
        actions_row = Adw.ActionRow()

        edit_btn = Gtk.Button(label=_("Edit…"))
        edit_btn.add_css_class("flat")
        edit_btn.set_valign(Gtk.Align.CENTER)
        edit_btn.connect(
            "clicked",
            lambda *_: ThemeEditor(
                parent_window,
                existing_theme=theme,
                on_installed=lambda t: _after_change(
                    group, parent_window, converter, refresher
                ),
            ).present(parent_window),
        )
        actions_row.add_suffix(edit_btn)

        del_btn = Gtk.Button(label=_("Uninstall"))
        del_btn.add_css_class("destructive-action")
        del_btn.add_css_class("flat")
        del_btn.set_valign(Gtk.Align.CENTER)
        del_btn.connect("clicked", lambda btn, *_: _on_uninstall(
            theme.slug, btn.get_root() or parent_window, group, converter,
            refresher,
        ))
        actions_row.add_suffix(del_btn)
        row.add_row(actions_row)

    return row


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
    # Show a toast via the window's toast overlay (fixes #2)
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
    display_name = all_themes.get(slug, type("T", (), {"name": slug})()).name

    dialog = Adw.AlertDialog(
        heading=_("Uninstall theme?"),
        body=_("'{display_name}' will be removed from your themes folder.").format(display_name=display_name),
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
