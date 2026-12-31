"""
presenter — The two windows of a talk.

=================== ======================================================
``presenter_window`` what the speaker sees, and where the talk is
``slideshow_window`` what the room sees
``monitors``         which screen the room's window goes on
``timer``            the clock, the pace and what each slide took
``teleprompter``     the running script
``pointing``         the pointer and the zoom, for the room to follow
``keys``             what each key does during a talk
``overview``         every slide at once, to pick one from
``progress``         the row of dots under the header
``stops``            slides and reveal steps, as presses of the advance key
``stage_style``      the dark colours of the speaker's window
=================== ======================================================
"""

from .presenter_window import PresenterWindow
from .slideshow_window import CROSSFADE_MS, NoAudience, PresenterHost, SlideshowWindow
from .stops import stops_from

__all__ = ["CROSSFADE_MS", "NoAudience", "PresenterHost", "PresenterWindow",
           "SlideshowWindow", "stops_from"]
