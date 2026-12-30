"""
stage_style.py — The dark colours of the speaker's window.

A stage view, read in a dark room: the one window that does not follow the
system style.
"""

from __future__ import annotations

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gtk

_CSS = """
#presenter-window { background: #111111; color: #e8e8e8; }
#presenter-window .presenter-left
  { background: #1a1a1a; border-right: 1px solid #333; }
#presenter-window .notes-title { color: #ffffff; font-weight: bold; }
#presenter-window .thumb-label { color: #888888; font-size: 0.75em; }
#presenter-window .counter-label { color: #aaaaaa; }
/* The header bar and the progress strip under it are one surface, so they
   carry the same fill and only the strip draws the edge. */
#presenter-window headerbar
  { background: #0d0d0d; color: #e8e8e8; border: none; box-shadow: none; }
#presenter-window headerbar button { color: #e8e8e8; }
#presenter-window .presenter-progress
  { background: #0d0d0d; border-bottom: 1px solid #2a2a2a; }
#presenter-window .pace-label { color: #8a8a8a; }
#presenter-window .pace-label.ahead  { color: #78c078; }
#presenter-window .pace-label.behind { color: #e0a45c; }
#presenter-window .timer-paused { opacity: 0.45; }
#presenter-window .rehearsal-label { color: #f0b060; font-weight: bold; }
/* Dark in the light style too. */
#presenter-window banner > revealer > widget
  { background: #3a2e14; color: #f0d8a8; }
#presenter-window banner button { background: alpha(#ffffff, 0.12); color: #ffffff; }
#presenter-window popover > contents, #presenter-window popover > arrow
  { background: #2a2a2a; color: #e8e8e8; }
/* The slide the room does not see, behind the words that say so. */
#presenter-window .unseen { opacity: 0.3; }
#presenter-window .blank-mark
  { background: #000000; color: #ffffff; font-weight: bold;
    padding: 6px 14px; border-radius: 99px; }
#presenter-window .overview-grid { background: #111111; }
#presenter-window .overview-grid flowboxchild
  { border-radius: 8px; padding: 6px; }
#presenter-window .overview-grid flowboxchild:selected
  { background: alpha(#ffffff, 0.12); }
#presenter-window .overview-grid flowboxchild.current .thumb-label
  { color: #ffffff; font-weight: bold; }
#presenter-window .overview-grid flowboxchild.skipped picture { opacity: 0.45; }
"""

#: What changes when the desktop asks for high contrast.
_CONTRAST_CSS = """
#presenter-window, #presenter-window headerbar button { color: #ffffff; }
#presenter-window .thumb-label, #presenter-window .counter-label,
#presenter-window .pace-label { color: #e0e0e0; }
#presenter-window .pace-label.ahead  { color: #a0f0a0; }
#presenter-window .pace-label.behind { color: #ffc880; }
#presenter-window .timer-paused { opacity: 0.75; }
"""


def high_contrast() -> bool:
    """Whether the desktop asks for more contrast."""
    return Adw.StyleManager.get_default().get_high_contrast()


class StageStyle:
    """
    The stylesheet, on the display for as long as the window is open.

    Every selector is scoped under ``#presenter-window``, so nothing outside
    that window can match.  Not on the window's own style context: in GTK 4 a
    provider there styles that widget and not its children.
    """

    def __init__(self) -> None:
        self._provider: Gtk.CssProvider | None = Gtk.CssProvider()
        self._provider.load_from_string(
            _CSS + _CONTRAST_CSS if high_contrast() else _CSS)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), self._provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    def remove(self) -> None:
        """Take it down with the window.  Safe to call twice."""
        if self._provider is not None:
            Gtk.StyleContext.remove_provider_for_display(
                Gdk.Display.get_default(), self._provider)
            self._provider = None
