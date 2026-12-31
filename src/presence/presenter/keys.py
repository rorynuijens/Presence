"""
keys.py — What each key does during a talk.

A presentation clicker is a keyboard, so its keys are here too: Page Down and
Page Up, and "." for a black screen.
"""

from __future__ import annotations

import gi
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk

#: Held down, these make a key a shortcut of something else.
SHORTCUT_KEYS = int(Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK
                    | Gdk.ModifierType.SUPER_MASK | Gdk.ModifierType.META_MASK)

#: The keys that go somewhere in the talk, or end it, and what each calls in
#: the presenter.  Down and Up move by slide, past whatever it is still
#: revealing: the way out when the room has read ahead of the build anyway.
MOVES = {
    Gdk.KEY_Right: "_next", Gdk.KEY_Page_Down: "_next", Gdk.KEY_space: "_next",
    Gdk.KEY_KP_Right: "_next", Gdk.KEY_KP_Page_Down: "_next",
    Gdk.KEY_Left: "_prev", Gdk.KEY_Page_Up: "_prev", Gdk.KEY_BackSpace: "_prev",
    Gdk.KEY_KP_Left: "_prev", Gdk.KEY_KP_Page_Up: "_prev",
    Gdk.KEY_Down: "_next_slide", Gdk.KEY_KP_Down: "_next_slide",
    Gdk.KEY_Up: "_prev_slide", Gdk.KEY_KP_Up: "_prev_slide",
    Gdk.KEY_Home: "_first_slide", Gdk.KEY_KP_Home: "_first_slide",
    Gdk.KEY_End: "_last_slide", Gdk.KEY_KP_End: "_last_slide",
    # The presenter is maximized, not fullscreen, so Escape closes it.
    Gdk.KEY_Escape: "close",
}

#: The keys that do something else, with what each calls and says.
ACTS = {
    Gdk.KEY_g: ("_open_overview",), Gdk.KEY_G: ("_open_overview",),
    Gdk.KEY_p: ("_toggle_pause",), Gdk.KEY_P: ("_toggle_pause",),
    Gdk.KEY_b: ("_toggle_blank", "black"), Gdk.KEY_B: ("_toggle_blank", "black"),
    Gdk.KEY_period: ("_toggle_blank", "black"),
    Gdk.KEY_KP_Decimal: ("_toggle_blank", "black"),
    Gdk.KEY_w: ("_toggle_blank", "white"), Gdk.KEY_W: ("_toggle_blank", "white"),
}

#: What puts the grid of slides away.
GRID_KEYS = (Gdk.KEY_g, Gdk.KEY_G, Gdk.KEY_Escape)

#: What shows the pointer for as long as it is held.
POINTER_KEYS = (Gdk.KEY_l, Gdk.KEY_L)
