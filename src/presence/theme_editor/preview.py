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
from ..handlers import Delayed, connect
from ..i18n import _
from ..memory import release_unused
from ..resources import ui_path
from ..slides.colours import contrast_ratio
from ..slides.live import LiveProcess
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
        self._paused = Delayed(_PREVIEW_DEBOUNCE_MS, self._render)
        self._live = LiveProcess()
        self._drawing = False       # a thread is at work
        self._stale   = False       # and what it draws is out of date
        self._closed  = False
        self._contrast_labels = [
            self._body_contrast, self._accent_contrast, self._title_contrast]

    def start(self, source: Callable[[], tuple[Theme, str]]) -> None:
        """Draw what *source* answers now, and again on every change."""
        self._source = source
        self.update_contrast()
        connect(self._slide_drop, "notify::selected", self.schedule)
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
        self._paused.start()
        return GLib.SOURCE_REMOVE

    def _render(self) -> None:
        """Draw on a thread, one slide at a time and always the latest."""
        if self._closed:
            return
        if self._drawing:
            self._stale = True
            return
        self._drawing, self._stale = True, False
        theme, custom_css = self._source()
        threading.Thread(
            target=self._draw,
            args=(theme, custom_css, _SLIDES[self._slide_drop.get_selected()]),
            daemon=True).start()

    def _draw(self, theme: Theme, custom_css: str, index: int) -> None:
        png = None
        try:
            png = draw_sample(sample_css(theme, DEFAULT_RATIO, custom_css),
                              DEFAULT_RATIO, index, _WIDTH, self._live)
        except Exception as exc:        # the last good picture stays
            if not self._closed:        # else it was stopped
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
        """
        self._closed = True
        self._paused.cancel()
        self._picture.set_paintable(None)
        self._live.close()
