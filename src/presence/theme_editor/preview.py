"""
preview.py — The theme as it is being edited, drawn on a slide.

The slide is shown by a WebKit view when WebKit is installed.  Under it is
the one place contrast is reported, for the three pairings that matter.
"""

from __future__ import annotations

import dataclasses
import logging
import os
import tempfile
from pathlib import Path
from collections.abc import Callable

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk

from ..i18n import _
from ..resources import ui_path
from ..slides.colours import contrast_ratio
from ..slides.css import build_css
from ..slides.themes import ASPECT_RATIOS, Theme
from .form import CONTRAST_AA, CONTRAST_AAA

log = logging.getLogger(__name__)

try:
    gi.require_version("WebKit", "6.0")
    from gi.repository import WebKit
    _WEBKIT_VERSION = 6
except (ValueError, ImportError):
    try:
        gi.require_version("WebKit2", "4.1")
        from gi.repository import WebKit2 as WebKit
        _WEBKIT_VERSION = 4
    except (ValueError, ImportError):
        WebKit = None
        _WEBKIT_VERSION = None

_PREVIEW_DEBOUNCE_MS = 300

_PREVIEW_MD = """\
# Slide heading

Body text with **bold** and *italic* words.

- First bullet point
- Second bullet point
- Third bullet point

`inline code` and a blockquote:

> This is a blockquote spanning multiple lines.

> [!tip]
> This is a tip callout box.
"""


#: What the page may load: only what is written into it.  Decision 0026.
_POLICY = ("default-src 'none'; style-src 'unsafe-inline'; "
           "img-src data:; font-src data:")


def _stay_here(_webview, decision, kind) -> bool:
    """Follow nothing.  The page itself comes from load_html()."""
    if (kind == WebKit.PolicyDecisionType.NAVIGATION_ACTION
            and decision.get_navigation_action().get_request().get_uri()
            == "about:blank"):
        return False
    decision.ignore()
    return True


def _new_webview() -> Gtk.Widget:
    """A web view that runs no script, keeps nothing and loads nothing."""
    settings = WebKit.Settings()
    settings.set_enable_javascript(False)
    settings.set_enable_page_cache(False)
    if _WEBKIT_VERSION == 6:
        net = WebKit.NetworkSession.new_ephemeral()
        webview = WebKit.WebView(settings=settings, network_session=net)
    else:
        ctx = WebKit.WebContext.new_ephemeral()
        webview = WebKit.WebView.new_with_context(ctx)
        webview.set_settings(settings)
    webview.connect("decide-policy", _stay_here)
    webview.set_hexpand(True)
    webview.set_vexpand(True)
    return webview


@Gtk.Template(resource_path=ui_path("theme-preview"))
class ThemePreview(Gtk.Box):
    """The preview panel.  *source* answers the theme and its custom CSS."""

    __gtype_name__ = "PresenceThemePreview"

    _slide_drop: Gtk.DropDown  = Gtk.Template.Child("slide_drop")
    _top_line:   Gtk.Separator = Gtk.Template.Child("top_line")
    _no_webkit:  Gtk.Label     = Gtk.Template.Child("no_webkit")
    _body_contrast:   Gtk.Label = Gtk.Template.Child("body_contrast")
    _accent_contrast: Gtk.Label = Gtk.Template.Child("accent_contrast")
    _title_contrast:  Gtk.Label = Gtk.Template.Child("title_contrast")

    def __init__(self) -> None:
        super().__init__()
        self._source: Callable[[], tuple[Theme, str]] | None = None
        self._debounce: int | None = None
        self._tmp_css:  str | None = None
        self._webview = _new_webview() if WebKit is not None else None
        if self._webview is not None:
            self.insert_child_after(self._webview, self._top_line)
            self.remove(self._no_webkit)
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
        self._debounce = None
        if self._webview is None:
            return GLib.SOURCE_REMOVE

        slide_type = self._slide_drop.get_selected()
        try:
            theme, custom_css = self._source()
            if self._tmp_css is not None:
                Path(self._tmp_css).unlink(missing_ok=True)
                self._tmp_css = None

            if custom_css.strip():
                fd, tmp_path = tempfile.mkstemp(suffix=".css")
                try:
                    os.write(fd, custom_css.encode("utf-8"))
                finally:
                    os.close(fd)
                theme = dataclasses.replace(theme, custom_css_path=tmp_path)
                self._tmp_css = tmp_path
            else:
                theme = dataclasses.replace(theme, custom_css_path="")

            width, height = ASPECT_RATIOS["16:9"]
            css = build_css(theme, width, height, logo_b64=None)

            # So that no CSS can end the style element and go on as HTML.
            css = css.replace("</", "<\\/")

            body = _slide_html(slide_type)

            SCALE = 0.3125
            scaled_w = int(1280 * SCALE)
            scaled_h = int(720  * SCALE)
            scale_css = (
                "<style>"
                "html,body{margin:0;padding:0;height:100%;background:#111;"
                "display:flex;align-items:center;justify-content:center;}"
                f".slide-wrapper{{width:{scaled_w}px;height:{scaled_h}px;"
                f"overflow:hidden;flex-shrink:0;}}"
                f".slide-wrapper .slide{{transform-origin:top left;"
                f"transform:scale({SCALE});width:1280px;height:720px;"
                "page-break-after:unset !important;}}"
                "</style>"
            )
            html = (
                "<!DOCTYPE html><html lang='en'><head>"
                "<meta charset='UTF-8'>"
                f'<meta http-equiv="Content-Security-Policy" content="{_POLICY}">'
                f"<style>{css}</style>{scale_css}"
                "</head><body>"
                f"<div class='slide-wrapper'>{body}</div>"
                "</body></html>"
            )
            self._webview.load_html(html, "about:blank")
        except Exception as exc:
            log.warning("Preview render failed: %s", exc)
        return GLib.SOURCE_REMOVE

    def shut_down(self) -> None:
        """Stop drawing, and end the preview's web process."""
        if self._debounce is not None:
            GLib.source_remove(self._debounce)
            self._debounce = None
        if self._tmp_css is not None:
            Path(self._tmp_css).unlink(missing_ok=True)
            self._tmp_css = None
        self._drop_webview()

    def _drop_webview(self) -> None:
        """
        End the preview's web process.

        A closed dialog is not freed while the app runs, and the web view in
        it would keep a process of its own alive for every time the editor
        was opened.
        """
        if self._webview is None:
            return
        # Cleared first: a late preview has nowhere to go.
        webview, self._webview = self._webview, None
        webview.terminate_web_process()
        webview.get_parent().remove(webview)


def _slide_html(slide_type: int) -> str:
    """The slide to draw: a cover, the callouts, or a page of content."""
    if slide_type == 1:
        return (
            "<div class='slide title-slide'>"
            "<h1>Presentation title</h1>"
            "<h2>A subtitle or tagline</h2>"
            "<p class='title-meta'>Author · 2025</p>"
            "</div>"
        )
    if slide_type == 2:
        return (
            "<div class='slide'>"
            "<h2>Callout types</h2>"
            "<div class='callout-tip'><p>Tip — useful hints</p></div>"
            "<div class='callout-info'><p>Info — neutral info</p></div>"
            "<div class='callout-warning'><p>Warning</p></div>"
            "<div class='callout-danger'><p>Danger</p></div>"
            "</div>"
        )
    from ..slides.renderer import render_slide_content
    rendered = render_slide_content(_PREVIEW_MD)
    pg_num = (
        "<div class='slide-number'>1 / 4</div>"
        "<div class='progress-bar-track'>"
        "<div class='progress-bar-fill' style='width:25%'></div>"
        "</div>"
    )
    return f"<div class='slide'>{rendered}{pg_num}</div>"
