"""
overview.py — Every slide at once, to pick one from.
"""

from __future__ import annotations

import math

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from ..app_utils import png_bytes_to_texture
from ..i18n import _
from ..resources import ui_path


@Gtk.Template(resource_path=ui_path("overview-slide"))
class OverviewSlide(Gtk.FlowBoxChild):
    """One slide in the grid: its picture, number and title."""

    __gtype_name__ = "PresenceOverviewSlide"

    _frame:   Gtk.AspectFrame = Gtk.Template.Child("frame")
    _picture: Gtk.Picture     = Gtk.Template.Child("picture")
    _caption: Gtk.Label       = Gtk.Template.Child("caption")

    def __init__(self, number: int, title: str, png: bytes | None,
                 ratio: float) -> None:
        super().__init__()
        self._frame.set_ratio(ratio)
        self._picture.set_paintable(png_bytes_to_texture(png) if png else None)
        self._caption.set_label(f"{number}  {title}")
        self.update_property(
            [Gtk.AccessibleProperty.LABEL],
            [_("Slide {number}: {title}").format(number=number, title=title)])


@Gtk.Template(resource_path=ui_path("slide-overview"))
class SlideOverview(Gtk.FlowBox):
    """The grid, filled the first time it is shown."""

    __gtype_name__ = "PresenceSlideOverview"

    def __init__(self) -> None:
        super().__init__()
        self.slides: list[OverviewSlide] = []

    def fill(self, slide_info: list[dict], thumbnails: list) -> None:
        """Put every slide in the grid, unless they are there already."""
        if self.slides or not slide_info:
            return
        # A column count from the size of the deck, not the width of the
        # pictures: a Gtk.Picture asks for its texture's own width, and left
        # to choose, the grid laid nine slides out two abreast.
        columns = max(3, min(6, math.ceil(math.sqrt(len(slide_info)))))
        self.set_min_children_per_line(columns)
        self.set_max_children_per_line(columns)
        ratio = _slide_ratio(thumbnails)
        for index, info in enumerate(slide_info):
            slide = OverviewSlide(
                index + 1, info.get("title") or f"Slide {index + 1}",
                thumbnails[index] if index < len(thumbnails) else None, ratio)
            self.append(slide)
            self.slides.append(slide)

    def pick(self, current: int) -> None:
        """Mark slide *current* as the one on screen, and start from it."""
        for index, slide in enumerate(self.slides):
            if index == current:
                slide.add_css_class("current")
            else:
                slide.remove_css_class("current")
        if 0 <= current < len(self.slides):
            self.select_child(self.slides[current])
            self.slides[current].grab_focus()


def _slide_ratio(thumbnails: list) -> float:
    """The deck's width over its height, read off a thumbnail if there is one."""
    for png in thumbnails:
        if png:
            try:
                texture = png_bytes_to_texture(png)
                return texture.get_width() / max(1, texture.get_height())
            except Exception:
                break
    return 16 / 9
