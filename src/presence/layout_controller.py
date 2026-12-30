"""
layout_controller.py — How the window is laid out, and remembering it.

The strip on the left and how wide it is, the inspector on the right, and
the window's own size.  Each is written down a moment after it stops moving,
so that dragging stays smooth.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

from .handlers import Delayed, connect, connect_call
from .session import save_window_state
from .sidebar import sidebar_width
from .slides.thumbnails_render import rasterizer_available

if TYPE_CHECKING:                       # imported for the annotations only
    from .settle_clock import SettleClock
    from .sidebar import Sidebar

# How wide the text should stay beside the strip, and what it cannot do
# without; and the inspector's width (ui/main-window.blp).  They grow with the
# desktop's text size; the strip, which is pictures, does not.
_EDITOR_ROOM     = 540
_EDITOR_MIN      = 380
_INSPECTOR_WIDTH = 300


class LayoutHost(Protocol):
    """What this class needs from the window it belongs to."""

    sidebar: Sidebar
    clock:   SettleClock

    def connect(self, signal: str, handler) -> int: ...
    def get_width(self) -> int: ...
    def get_height(self) -> int: ...
    def is_maximized(self) -> bool: ...
    def get_scale_factor(self) -> int: ...


class LayoutController:
    """The strip, the inspector and the window's size."""

    def __init__(self, window: LayoutHost) -> None:
        self._win = window
        # Whether slides can be rasterized at all, so a machine without
        # Poppler or Cairo does not ask on every keystroke.
        self._can_rasterize: bool = rasterizer_available()
        # Writing the window's state down waits until nothing moves.
        self._save_later = Delayed(500, self._save_window_state)
        self._text_handler: int | None = None

    def attach(self, split: Adw.OverlaySplitView, narrow: Adw.Breakpoint,
               strip_btn: Gtk.ToggleButton, inspector: Adw.OverlaySplitView,
               inspector_btn: Gtk.ToggleButton) -> None:
        """Take the parts of the window this class moves."""
        self._split         = split
        self._narrow_bp     = narrow
        self._strip_btn     = strip_btn
        self._inspector     = inspector
        self._inspector_btn = inspector_btn

    def restore(self, state: dict) -> None:
        """Lay the window out as *state* left it, then follow every change."""
        # notify=False: this is reading the stored setting, not changing it.
        self._win.sidebar.set_thumbnail_size(
            state.get("thumbnail_size", 320), notify=False)
        self._apply_strip_width()

        connect(self._win.sidebar, "thumbnail-size-changed", self._on_thumbnail_size)
        connect(self._strip_btn, "toggled", self._on_strip_toggled)
        connect(self._split, "notify::show-sidebar", self._on_split_changed)
        connect(self._inspector_btn, "toggled", self._on_inspector_toggled)
        # Pressing Escape or beside the inspector closes it when it lies over
        # the text.
        connect(self._inspector, "notify::show-sidebar", self._on_inspector_changed)
        self._settings = Gtk.Settings.get_default()
        self._text_handler = connect_call(
            self._settings, "notify::gtk-xft-dpi", self._move_breakpoint)
        # Through the button, so that everything it does on a click happens.
        if state.get("theme_panel_visible", False):
            self._inspector_btn.set_active(True)

    def follow_size(self) -> None:
        """Write the window's size down whenever it changes from here on."""
        for prop in ("default-width", "default-height", "maximized"):
            connect(self._win, f"notify::{prop}", self._on_size_changed)

    def stop(self) -> None:
        """The window is closing: write nothing more down."""
        self._save_later.cancel()
        if self._text_handler is not None:
            self._settings.disconnect(self._text_handler)
            self._text_handler = None

    # ── The strip ─────────────────────────────────────────────────────────────

    def _apply_strip_width(self) -> None:
        """
        Size the strip to the chosen thumbnail size, and move the breakpoint.

        Both bounds are set to the same number so the strip is exactly that
        wide: OverlaySplitView otherwise sizes its sidebar as a fraction of
        the window and the maximum alone would not widen it.
        """
        width = sidebar_width(self._win.sidebar.thumbnail_width)
        self._split.set_min_sidebar_width(width)
        self._split.set_max_sidebar_width(width)
        self._move_breakpoint()

    def _move_breakpoint(self) -> None:
        """
        Make the strip a drawer once the text would be left too little room.

        That is about 540 pixels, or the editor's own minimum beside an open
        inspector: the strip gives way first, because the inspector is used
        together with the text.
        """
        beside = (_EDITOR_MIN + _INSPECTOR_WIDTH
                  if self._inspector_btn.get_active() else _EDITOR_ROOM)
        width = (sidebar_width(self._win.sidebar.thumbnail_width)
                 + round(beside * self._text_scale()))
        self._narrow_bp.set_condition(
            Adw.BreakpointCondition.parse(f"max-width: {width}px"))

    @staticmethod
    def _text_scale() -> float:
        """How large the desktop asks for its text, 1.0 being as usual."""
        return Adw.LengthUnit.to_px(Adw.LengthUnit.SP, 1.0, None)

    def live_render_width(self) -> int | None:
        """
        Width to rasterize the slide under the cursor at, or None for nobody.

        The strip is the only thing that shows it now, so this is its
        thumbnail size in device pixels — and None whenever the strip is put
        away or the machine cannot rasterize, so a writer who has hidden it
        pays nothing for it.
        """
        if not self._can_rasterize or not self._split.get_show_sidebar():
            return None
        return self._win.sidebar.thumbnail_width * max(1, self._win.get_scale_factor())

    def _on_thumbnail_size(self, _sidebar, width: int) -> None:
        """
        The size slider moved: widen the strip, then catch up behind it.

        The resize itself is immediate — the pictures are already rasterized
        larger than the slider can ask for, so this is a relayout.  The two
        slower consequences are deferred so a drag stays smooth: writing the
        setting down, and re-rendering the slide under the cursor, whose
        picture came from the live path at the old size rather than from the
        build's oversized one.
        """
        self._apply_strip_width()
        self._save_later.start()
        self._win.clock.request_render_soon()

    def _on_strip_toggled(self, btn: Gtk.ToggleButton) -> None:
        """Show or hide the slide panel (F9)."""
        self._split.set_show_sidebar(btn.get_active())

    def toggle_strip(self, *_args) -> None:
        self._strip_btn.set_active(not self._strip_btn.get_active())

    def _on_split_changed(self, split, _param) -> None:
        self._strip_btn.set_active(split.get_show_sidebar())

    # ── The inspector ─────────────────────────────────────────────────────────

    def _on_inspector_toggled(self, btn: Gtk.ToggleButton) -> None:
        """Show or hide the inspector (F10)."""
        self._move_breakpoint()
        self._inspector.set_show_sidebar(btn.get_active())
        self._save_window_state()

    def _on_inspector_changed(self, split, _param) -> None:
        self._inspector_btn.set_active(split.get_show_sidebar())

    def toggle_inspector(self, *_args) -> None:
        self._inspector_btn.set_active(not self._inspector_btn.get_active())

    # ── The window's size ─────────────────────────────────────────────────────

    def _on_size_changed(self, *_args) -> None:
        # Debounce: only write the session after 500 ms of no resize events.
        self._save_later.start()

    def _save_window_state(self) -> None:
        """Write the full window state — every caller saves every key."""
        save_window_state({
            "width":               self._win.get_width(),
            "height":              self._win.get_height(),
            "maximized":           self._win.is_maximized(),
            "theme_panel_visible": self._inspector_btn.get_active(),
            "thumbnail_size":      self._win.sidebar.thumbnail_width,
        })


