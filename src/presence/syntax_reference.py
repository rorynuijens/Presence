"""
syntax_reference.py — The cheat sheet at the foot of the theme panel.

It teaches the slide syntax beside the document, so nobody has to open
documentation for it.  Collapsed until it is asked for.
"""

from __future__ import annotations

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from .i18n import _
from .resources import ui_path

# Each entry: (what it makes, what to type, tooltip)
_SYNTAX = [
    # Structure
    (_("New slide"),       "---",          _("Separate slides with three dashes")),
    (_("Speaker notes"),   "^^^",          _("Notes below ^^^ are presenter-only")),
    (_("Two columns"),     "|||",          _("Split slide into two columns")),
    # Headings
    (_("Title (H1)"),      "# Heading",    _("Large title — use on cover slides")),
    (_("Section (H2)"),    "## Heading",   _("Section heading")),
    (_("Slide head (H3)"), "### Heading",  _("Main slide heading")),
    # Inline
    (_("Bold"),            "**text**",     _("Bold text")),
    (_("Italic"),          "*text*",       _("Italic text")),
    (_("Strikethrough"),   "~~text~~",     _("Crossed-out text")),
    (_("Code"),            "`code`",       _("Inline code")),
    (_("Link"),            "[text](url)",  _("Hyperlink")),
    (_("Comment"),         "<!-- note -->",_("Hidden comment, not on slide")),
    # Block
    (_("Bullet"),          "- item",       _("Unordered list item")),
    (_("Numbered"),        "1. item",      _("Ordered list item")),
    (_("Quote"),           "> text",       _("Blockquote")),
    (_("Code block"),      "```\ncode\n```", _("Fenced code block")),
    # Images
    (_("Image"),           "![description](path)",
     _("The slide decides where it goes")),
    (_("Place it"),        "![…](path){left}",
     "left, right, top, bottom, background, full"),
    (_("Treat it"),        "![…](path){sepia}",
     "bw, greyscale, sepia, blur, lighten, darken, tint-navy"),
    # Callouts
    (_("Tip callout"),     "> [!tip]\n> text",    _("Green tip callout box")),
    (_("Info callout"),    "> [!info]\n> text",   _("Blue info callout box")),
    (_("Warning"),         "> [!warning]\n> text",_("Yellow warning callout box")),
]


@Gtk.Template(resource_path=ui_path("syntax-row"))
class SyntaxRow(Gtk.Box):
    """One entry of the reference."""

    __gtype_name__ = "PresenceSyntaxRow"

    _name:   Gtk.Label = Gtk.Template.Child("name")
    _syntax: Gtk.Label = Gtk.Template.Child("syntax")

    def __init__(self, name: str, syntax: str, tooltip: str) -> None:
        super().__init__()
        self.set_tooltip_text(tooltip)
        self._name.set_label(name)
        self._syntax.set_label(syntax)


@Gtk.Template(resource_path=ui_path("syntax-reference"))
class SyntaxReference(Gtk.Box):
    """Every piece of slide syntax, one row each."""

    __gtype_name__ = "PresenceSyntaxReference"

    def __init__(self) -> None:
        super().__init__()
        for entry in _SYNTAX:
            self.append(SyntaxRow(*entry))
