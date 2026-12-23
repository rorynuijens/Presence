"""
inspector.py — Right panel holding the deck's settings, and one picture's.

Choosing a theme happens in a chooser dialog, which is where a
once-per-deck task belongs, so the panel is the deck's own settings and the
picture's.

It carries two contexts, and the stack that switches between them is why
this class exists rather than the pages being packed directly.  "Deck" is
theme, aspect ratio and logo — everything that applies to every slide, which
the panel writes into the document's frontmatter.  "Image" is the picture
the writer just clicked, whose placement and treatment are written into an
attribute block on its own tag.

Which context is showing is a consequence of where the writer is looking,
never a mode they have to put the panel into: clicking a picture opens the
image context, and moving off it goes back to the deck.  Adding a third
means adding a page and a matching ``show_*_context()`` method.
"""

from __future__ import annotations

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from .i18n import _
from .resources import ui_path


@Gtk.Template(resource_path=ui_path("inspector"))
class Inspector(Gtk.Box):
    """
    The two settings pages, plus the one header naming whichever is showing.

    The caller owns both page widgets and keeps talking to them directly (the
    ThemePanel and the ImagePanel); the Inspector supplies the width, the
    title, the separator under it, and the switch between the two.
    """

    __gtype_name__ = "PresenceInspector"

    _title: Gtk.Label = Gtk.Template.Child("title")
    _stack: Gtk.Stack = Gtk.Template.Child("stack")

    def __init__(self, slide_page: Gtk.Widget,
                 image_page: Gtk.Widget | None = None) -> None:
        super().__init__()
        slide_page.set_vexpand(True)
        self._stack.add_named(slide_page, "slide")
        if image_page is not None:
            image_page.set_vexpand(True)
            self._stack.add_named(image_page, "image")

        self._slide_page = slide_page
        self._image_page = image_page

    # ── Contexts ─────────────────────────────────────────────────────────

    @property
    def context(self) -> str:
        """Which page is showing: 'slide' or 'image'."""
        return self._stack.get_visible_child_name() or "slide"

    def show_slide_context(self) -> None:
        """Go back to the deck's own settings."""
        if self.context != "slide":
            self._stack.set_visible_child_name("slide")
        self._title.set_label(_("Deck"))

    def show_image_context(self, attrs: dict, description: str) -> None:
        """
        Show the image controls, filled in from the picture just clicked.

        Re-filling an already-visible page is what happens when the writer
        moves from one picture to another, so this is safe to call over and
        over.  *attrs* is what that picture pinned — the empty dict where it
        pinned nothing, which reads as "Automatic" in every row.
        """
        if self._image_page is None:
            return
        self._image_page.select_attrs(attrs, description)
        if self.context != "image":
            self._stack.set_visible_child_name("image")
        self._title.set_label(_("Image"))
