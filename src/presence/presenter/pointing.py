"""
pointing.py — The pointer and the zoom: showing the room where to look.

The speaker points at, and drags over, the picture of the slide in their own
window.  Places are fractions of the slide, because the two windows show it
at different sizes.  Nothing is drawn on the slide itself and nothing is kept.
"""

from __future__ import annotations

from typing import NamedTuple, Protocol

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Graphene, Gsk, Gtk

from ..handlers import connect, connect_call
from ..i18n import _
from .keys import POINTER_KEYS

#: A place on the slide: how far across and how far down, each from 0 to 1.
Place = tuple[float, float]

#: The smallest part the room can be shown, as a share of the slide's width
#: and of its height.
SMALLEST_PART = 0.05
#: A drag shorter than this is a click with an unsteady hand.
SHORTEST_DRAG = 0.02


class Part(NamedTuple):
    """The part of the slide the room sees, in shares of its width and height."""

    x: float
    y: float
    width: float
    height: float

    def place_in(self, place: Place) -> Place | None:
        """Where *place* on the slide is in this part, or None outside it."""
        across = (place[0] - self.x) / self.width
        down = (place[1] - self.y) / self.height
        return (across, down) if 0 <= across <= 1 and 0 <= down <= 1 else None


#: The slide, all of it.
WHOLE = Part(0.0, 0.0, 1.0, 1.0)


def part_between(start: Place, end: Place) -> Part | None:
    """
    The part a drag from *start* to *end* asks for, or None for a mere click.

    Exactly what was dragged over, in any shape.  Only a very thin or small
    one grows, and moves back where that would take it off the slide.
    """
    across, down = abs(end[0] - start[0]), abs(end[1] - start[1])
    if max(across, down) < SHORTEST_DRAG:
        return None
    width, height = max(SMALLEST_PART, across), max(SMALLEST_PART, down)
    return Part(min(start[0], end[0], 1 - width),
                min(start[1], end[1], 1 - height), width, height)


def _colour(red: float, green: float, blue: float, alpha: float = 1.0) -> Gdk.RGBA:
    colour = Gdk.RGBA()
    colour.red, colour.green, colour.blue, colour.alpha = red, green, blue, alpha
    return colour


class SlideMarks(Gtk.Widget):
    """
    The dot, and the frame around the part the room sees, over a slide.

    Drawn as shapes and not with cairo: a moving dot would otherwise send the
    whole screen, 33 MB of it at 4K, to the graphics card at every step.
    """

    __gtype_name__ = "PresenceSlideMarks"

    #: The dot's radius, as a share of the screen's width and in pixels.
    RADIUS = 0.008
    SMALLEST_RADIUS = 5.0

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        #: The slide's width over its height.
        self.ratio = 16 / 9
        self.dot: Place | None = None
        self.frame: Part | None = None

    def show(self, dot: Place | None, frame: Part | None = None) -> None:
        """Draw *dot* and *frame*, each only if there is one."""
        if (dot, frame) != (self.dot, self.frame):
            self.dot, self.frame = dot, frame
            self.queue_draw()

    def _slide(self) -> tuple[float, float, float, float]:
        """Where the slide is in this widget: the middle, as large as fits."""
        width, height = self.get_width(), self.get_height()
        wide = min(width, height * self.ratio)
        high = wide / self.ratio
        return (width - wide) / 2, (height - high) / 2, wide, high

    def place_at(self, x: float, y: float, clamped: bool = False) -> Place | None:
        """The place on the slide at (*x*, *y*), or None beside the slide."""
        left, top, wide, high = self._slide()
        if wide <= 0 or high <= 0:
            return None
        across, down = (x - left) / wide, (y - top) / high
        if clamped:
            return min(max(across, 0.0), 1.0), min(max(down, 0.0), 1.0)
        return (across, down) if 0 <= across <= 1 and 0 <= down <= 1 else None

    def do_snapshot(self, snapshot: Gtk.Snapshot) -> None:
        if self.frame is not None:
            self._draw_frame(snapshot, self.frame)
        if self.dot is not None:
            self._draw_dot(snapshot, self.dot)

    def _draw_frame(self, snapshot: Gtk.Snapshot, part: Part) -> None:
        """A light line around the part, and the rest of the slide darker."""
        left, top, wide, high = self._slide()
        # On whole pixels, or a seam shows between two pieces of the shade.
        x, y = round(left + part.x * wide), round(top + part.y * high)
        w, h = round(part.width * wide), round(part.height * high)
        shade = _colour(0, 0, 0, 0.55)
        for box in ((left, top, wide, y - top),
                    (left, y + h, wide, top + high - y - h),
                    (left, y, x - left, h),
                    (x + w, y, left + wide - x - w, h)):
            if box[2] > 0 and box[3] > 0:
                snapshot.append_color(shade, Graphene.Rect().init(*box))
        # A dark line inside the light one, for a slide as light as it is.
        for inset, colour in ((0, _colour(1, 1, 1)), (2, _colour(0, 0, 0, 0.6))):
            line = Gsk.RoundedRect()
            line.init_from_rect(Graphene.Rect().init(
                x + inset, y + inset, max(1, w - 2 * inset),
                max(1, h - 2 * inset)), 0)
            thick = 2 if inset == 0 else 1
            snapshot.append_border(line, [thick] * 4, [colour] * 4)

    def _draw_dot(self, snapshot: Gtk.Snapshot, dot: Place) -> None:
        """Red in white in a dark edge, to stand out on any slide."""
        left, top, wide, high = self._slide()
        x, y = left + dot[0] * wide, top + dot[1] * high
        # By the screen and not by what is on it, which may be a narrow part.
        screen = min(self.get_width(), self.get_height() * 16 / 9)
        radius = max(self.SMALLEST_RADIUS, screen * self.RADIUS)
        for share, colour in ((1.45, _colour(0, 0, 0, 0.45)),
                              (1.3, _colour(1, 1, 1)),
                              (1.0, _colour(0.88, 0.11, 0.14))):
            r = radius * share
            box = Graphene.Rect().init(x - r, y - r, 2 * r, 2 * r)
            circle = Gsk.RoundedRect()
            circle.init_from_rect(box, r)
            snapshot.push_rounded_clip(circle)
            snapshot.append_color(colour, box)
            snapshot.pop()


class Room(Protocol):
    """What the pointer and the zoom need from the audience's window."""

    def point(self, place: Place | None, /) -> None: ...
    def show_part(self, part: Part | None, /) -> None: ...


class Pointing:
    """
    Follows the speaker's hand over the slide, and tells the room.

    The speaker's own picture always shows the whole slide, so that another
    part can be picked; the frame on it says what the room sees.
    """

    def __init__(self, marks: SlideMarks, pointer_btn: Gtk.ToggleButton,
                 whole_btn: Gtk.Button, room: Room) -> None:
        self._marks = marks
        self._pointer_btn = pointer_btn
        self._whole_btn = whole_btn
        self._room = room
        #: The part the room sees, or None for the whole slide.
        self.part: Part | None = None
        self._held = False                      # the pointer's key is down
        self._blank = False                     # the room sees no slide
        self._at: Place | None = None           # where the mouse is
        self._start = (0.0, 0.0)                # where a drag began, in pixels
        self._from: Place | None = None         # and on the slide
        self._asked: Part | None = None         # what it asks for so far
        self._pointed: Place | None = None      # what the room was last told

        marks.set_cursor(Gdk.Cursor.new_from_name("crosshair"))
        mouse = Gtk.EventControllerMotion()
        connect(mouse, "enter", self._on_mouse)
        connect(mouse, "motion", self._on_mouse)
        connect_call(mouse, "leave", self._on_leave)
        marks.add_controller(mouse)
        # The grid of slides takes the picture's place without a "leave".
        connect_call(marks, "unmap", self._on_leave)
        self._drag = Gtk.GestureDrag()
        connect(self._drag, "drag-begin", self._on_drag_begin)
        connect(self._drag, "drag-update", self._on_drag_update)
        connect_call(self._drag, "drag-end", self._on_drag_end)
        connect_call(self._drag, "cancel", self._drop_drag)
        marks.add_controller(self._drag)
        connect_call(pointer_btn, "toggled", self._show)
        connect_call(whole_btn, "clicked", self.show_whole)
        self._show()

    # ── The pointer ───────────────────────────────────────────────────────────

    def hold(self, held: bool) -> None:
        """The pointer's key went down, or came up."""
        if held != self._held:
            self._held = held
            self._show()

    def watch(self, window) -> None:
        """
        Hear the pointer's key come up in *window*, one of the talk's two.

        A window that loses the keyboard does not hear it, so that counts too.
        """
        if not isinstance(window, Gtk.Window):
            return                              # a rehearsal has no audience
        keys = Gtk.EventControllerKey()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        connect(keys, "key-released", self._on_key_up)
        window.add_controller(keys)
        connect(window, "notify::is-active", self._on_active)

    def _on_key_up(self, _keys, keyval: int, _keycode, _state) -> None:
        if keyval in POINTER_KEYS:
            self.hold(False)

    def _on_active(self, window: Gtk.Window, _property) -> None:
        if not window.is_active():
            self.hold(False)

    def set_blank(self, blank: bool) -> None:
        """There is nothing to point at on a blank screen."""
        self._blank = blank
        self._show()

    @property
    def _pointing(self) -> bool:
        return self._held or self._pointer_btn.get_active()

    def _on_mouse(self, _mouse, x: float, y: float) -> None:
        self._at = self._marks.place_at(x, y)
        if self._pointing:
            self._show()

    def _on_leave(self) -> None:
        self._at = None
        self._show()

    # ── The zoom ──────────────────────────────────────────────────────────────

    def _on_drag_begin(self, _drag, x: float, y: float) -> None:
        self._start = (x, y)
        self._from = self._marks.place_at(x, y, clamped=True)

    def _on_drag_update(self, _drag, dx: float, dy: float) -> None:
        to = self._marks.place_at(self._start[0] + dx, self._start[1] + dy,
                                  clamped=True)
        if self._from is not None and to is not None:
            self._asked = part_between(self._from, to)
            self._show()

    def _on_drag_end(self) -> None:
        asked = self._asked
        self._drop_drag()
        if asked is not None:
            self._zoom(asked)

    def _drop_drag(self) -> None:
        self._from = self._asked = None
        self._show()

    def _zoom(self, part: Part | None) -> None:
        self.part = part
        self._room.show_part(part)
        self._show()

    def show_whole(self) -> None:
        """Show the room the whole slide again."""
        if self.part is not None:
            self._zoom(None)

    def escape(self) -> bool:
        """Undo the zoom, or the drag that asks for one.  False without any."""
        if self._from is not None:
            self._drop_drag()
            self._drag.reset()
            return True
        if self.part is None:
            return False
        self.show_whole()
        return True

    def slide_changed(self) -> None:
        """Another slide is shown, and the room sees all of it."""
        self.part = None
        self._drop_drag()

    # ── What both windows show ────────────────────────────────────────────────

    def _show(self) -> None:
        """Bring the dot and the frame up to date, here and in the room."""
        pointed = None
        if self._pointing and not self._blank and self._at is not None:
            pointed = (self.part or WHOLE).place_in(self._at)
        self._marks.show(self._at if pointed is not None else None,
                         self._asked or self.part)
        # In the pointer's way, and drags have their own.
        self._marks.set_tooltip_text(
            None if self._pointing or self.part or self._from
            else _("Drag over a part to zoom in on it"))
        self._whole_btn.set_visible(self.part is not None)
        if pointed != self._pointed:
            self._pointed = pointed
            self._room.point(pointed)
