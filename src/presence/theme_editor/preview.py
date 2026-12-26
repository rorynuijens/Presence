"""
preview.py — The theme as it is being edited, drawn on a slide.

The slide is drawn by the code that draws the strip and the deck, so what it
shows is what a deck will look like.  Under it is the one place contrast is
reported, for the three pairings that matter.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk

from ..app_utils import png_bytes_to_texture
from ..i18n import _
from ..memory import release_unused
from ..resources import ui_path
from ..slides.colours import contrast_ratio
from ..slides.live import LiveRenderer
from ..slides.render_context import DEFAULT_RATIO
from ..slides.theme_sample import (CALLOUTS, CONTENT, TITLE, draw_sample,
                                   sample_css)
from ..slides.themes import Theme
from .form import CONTRAST_AA, CONTRAST_AAA

log = logging.getLogger(__name__)

_PREVIEW_DEBOUNCE_MS = 300
#: Sharp on a 2x display at the size the dialog gives it.
_WIDTH = 960
#: The slides of the sample, in the order the drop-down has them.
_SLIDES = (CONTENT, TITLE, CALLOUTS)


@Gtk.Template(resource_path=ui_path("theme-preview"))
class ThemePreview(Gtk.Box):
    """The preview panel.  *source* answers the theme and its custom CSS."""

    __gtype_name__ = "PresenceThemePreview"

    _slide_drop: Gtk.DropDown  = Gtk.Template.Child("slide_drop")
    _picture:    Gtk.Picture   = Gtk.Template.Child("picture")
    _body_contrast:   Gtk.Label = Gtk.Template.Child("body_contrast")
    _accent_contrast: Gtk.Label = Gtk.Template.Child("accent_contrast")
    _title_contrast:  Gtk.Label = Gtk.Template.Child("title_contrast")

    def __init__(self) -> None:
        super().__init__()
        self._source: Callable[[], tuple[Theme, str]] | None = None
        self._debounce: int | None = None
        self._live = LiveRenderer()
        self._drawing = False       # a thread is at work
        self._stale   = False       # and what it draws is out of date
        self._closed  = False
        self._contrast_labels = [
            self._body_contrast, self._accent_contrast, self._title_contrast]

    def start(self, source: Callable[[], tuple[Theme, str]]) -> None:
        """Draw what *source* answers now, and again on every change."""
        self._source = source
        self.update_contrast()
        self._slide_drop.connect("notify::selected", self.schedule)
        GLib.idle_add(self.schedule)

    def update_contrast(self) -> None:
        """Grade the three pairings a reader has to be able to read."""
        theme, _css = self._source()
        checks = [
            (_("Body text on background"),   theme.fg,       theme.bg),
            (_("Accent on background"),      theme.accent,   theme.bg),
            (_("Title text on title slide"), theme.title_fg, theme.title_bg),
        ]
        for lbl, (name, fg, bg) in zip(self._contrast_labels, checks):
            lbl.remove_css_class("error")
            lbl.remove_css_class("success")
            lbl.remove_css_class("dim-label")
            try:
                ratio = contrast_ratio(fg, bg)
                if ratio >= CONTRAST_AAA:
                    level, icon = "AAA", "✓"
                    lbl.add_css_class("success")
                elif ratio >= CONTRAST_AA:
                    level, icon = "AA", "✓"
                    lbl.add_css_class("dim-label")
                else:
                    level, icon = "fail", "✗"
                    lbl.add_css_class("error")
                lbl.set_text(f"{icon}  {name}: {ratio:.1f}:1 ({level})")
                lbl.update_property(
                    [Gtk.AccessibleProperty.LABEL],
                    [_("{name}: {ratio:.1f} to 1, {level}").format(
                        name=name, ratio=ratio, level=level)],
                )
            except Exception:
                lbl.add_css_class("dim-label")
                lbl.set_text(_("—  {name}: could not compute").format(name=name))

    def schedule(self, *_args) -> bool:
        """Draw the preview once the writer pauses."""
        if self._debounce is not None:
            GLib.source_remove(self._debounce)
        self._debounce = GLib.timeout_add(
            _PREVIEW_DEBOUNCE_MS, self._render
        )
        return GLib.SOURCE_REMOVE

    def _render(self) -> bool:
        """Draw on a thread, one slide at a time and always the latest."""
        self._debounce = None
        if self._closed:
            return GLib.SOURCE_REMOVE
        if self._drawing:
            self._stale = True
            return GLib.SOURCE_REMOVE
        self._drawing, self._stale = True, False
        theme, custom_css = self._source()
        threading.Thread(
            target=self._draw,
            args=(theme, custom_css, _SLIDES[self._slide_drop.get_selected()]),
            daemon=True).start()
        return GLib.SOURCE_REMOVE

    def _draw(self, theme: Theme, custom_css: str, index: int) -> None:
        png = None
        try:
            png = draw_sample(sample_css(theme, DEFAULT_RATIO, custom_css),
                              DEFAULT_RATIO, index, _WIDTH, self._live)
        except Exception as exc:        # the last good picture stays
            log.warning("Preview render failed: %s", exc)
        GLib.idle_add(self._drawn, png)

    def _drawn(self, png: bytes | None) -> bool:
        self._drawing = False
        if self._closed:
            release_unused()
        elif self._stale:
            self._render()
        elif png:
            self._picture.set_paintable(png_bytes_to_texture(png))
        return GLib.SOURCE_REMOVE

    def shut_down(self) -> None:
        """
        Stop drawing, and let go of the picture and what drew it.

        A closed dialog is not freed while the app runs.
        """
        self._closed = True
        if self._debounce is not None:
            GLib.source_remove(self._debounce)
            self._debounce = None
        self._picture.set_paintable(None)
        self._live.forget()
