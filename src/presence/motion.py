"""
motion.py — Whether the system has asked for less movement on screen.

GNOME has two switches for this.  "Reduce animation" turns GTK's animations
off altogether, and the accessibility setting for reduced motion is passed
to applications as GTK's reduced-motion preference (GTK 4.20 and later).
Anything in Presence that moves for show, rather than to say something,
asks here first and stays still when either is set.
"""
from __future__ import annotations

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

__all__ = ["reduces_motion"]


def reduces_motion(settings: "Gtk.Settings | None" = None) -> bool:
    """True when animations are off, or reduced motion is asked for."""
    settings = settings or Gtk.Settings.get_default()
    if settings is None:
        return True                     # no display: nothing to animate
    if not settings.get_property("gtk-enable-animations"):
        return True
    reduced = getattr(Gtk, "ReducedMotion", None)
    if reduced is None or settings.find_property(
            "gtk-interface-reduced-motion") is None:
        return False                    # an older GTK, which cannot say
    return (settings.get_property("gtk-interface-reduced-motion")
            == reduced.REDUCE)
