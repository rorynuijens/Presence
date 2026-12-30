"""
teleprompter.py — The running script of the whole talk.

A Gtk.TextView.  A teleprompter has to scroll itself to the section being
spoken and take the contrast out of the rest, and a text buffer does both
natively: a mark to scroll to, and a tag to dim with.
"""

from __future__ import annotations

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Pango

from ..i18n import _
from ..resources import ui_path
from ..slides.script import (
    BOLD, BULLET, CODE, HEADING, ITALIC, MONO, PARA, QUOTE, parse_script,
)
from .stage_style import high_contrast
from .stops import running_order, slide_title, talk_numbers


@Gtk.Template(resource_path=ui_path("teleprompter"))
class Teleprompter(Gtk.TextView):
    """Every slide's script in one document, with the current one lit."""

    __gtype_name__ = "PresenceTeleprompter"

    def __init__(self) -> None:
        super().__init__()
        # (start, end) character offsets of each slide's section of the
        # script, and a mark at each section's first line to scroll to.
        self._ranges: list[tuple[int, int]] = []
        self._marks:  list[Gtk.TextMark] = []
        self._css = Gtk.CssProvider()
        self.get_style_context().add_provider(
            self._css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self._build_tags()

    def set_font_size(self, size: int) -> None:
        """
        Colour and size the script pane; its tags scale relative to this.

        Carried by the pane's own provider rather than the window-wide one
        that dresses the rest of this window.  A GtkTextView paints its
        text on a child "text" node whose background comes from the theme,
        and reaching that node from a provider hung on the window left the
        pane white — with white headings on it, which is to say no
        headings at all.
        """
        css = (
            f"#presenter-script, #presenter-script text {{"
            f"  background-color: #111111; color: #e8e8e8;"
            f"  font-size: {size}px; }}"
        )
        self._css.load_from_string(css)

    def _build_tags(self) -> None:
        """
        The tags the script is painted with.

        Order matters: between two tags on the same characters the higher
        priority wins, and priority follows the order tags were added to the
        table.  "dim" is created last so that it beats every colour above
        it — a dimmed heading has to actually go grey.
        """
        buf = self.get_buffer()

        buf.create_tag("heading", weight=Pango.Weight.BOLD, scale=1.12,
                       foreground="#ffffff",
                       pixels_above_lines=28, pixels_below_lines=10)
        buf.create_tag("para", pixels_above_lines=18)
        # Negative indent hangs the marker to the left of the text, so a
        # wrapped item lines up under its own first word, not under the dot.
        buf.create_tag("bullet", left_margin=76, indent=-24,
                       pixels_above_lines=12)
        buf.create_tag("quote", left_margin=60, style=Pango.Style.ITALIC,
                       foreground="#b4b4b4", pixels_above_lines=18)
        buf.create_tag("code", family="monospace", scale=0.88,
                       foreground="#88ccff", left_margin=60,
                       pixels_above_lines=18)
        buf.create_tag("placeholder", style=Pango.Style.ITALIC,
                       foreground="#b4b4b4" if high_contrast() else "#5a5a5a",
                       pixels_above_lines=18)

        buf.create_tag(BOLD,   weight=Pango.Weight.BOLD, foreground="#ffffff")
        buf.create_tag(ITALIC, style=Pango.Style.ITALIC)
        buf.create_tag(MONO,   family="monospace", foreground="#88ccff")

        # Last, and therefore top of the pile.  Dark enough to drop out of
        # the way, light enough to read on purpose — a speaker glancing at
        # what is coming next should not have to lean in.
        buf.create_tag("dim", foreground="#a8a8a8" if high_contrast()
                       else "#606060")

    _BLOCK_TAGS = {
        HEADING: "heading",
        PARA:    "para",
        BULLET:  "bullet",
        QUOTE:   "quote",
        CODE:    "code",
    }

    def show_script(self, slide_info: list[dict]) -> None:
        """
        Lay the whole talk out as one document, section by section.

        Built once rather than per slide: the point of a running script is
        that the words either side of the current section stay on screen,
        and rebuilding the buffer on every keypress would throw away the
        scroll position that makes it readable.

        The skipped slides come after the talk, so that nobody reads on into
        one, and are there for when one is shown after all.
        """
        buf = self.get_buffer()
        buf.set_text("")
        numbers = talk_numbers(slide_info)
        ranges: dict[int, tuple[int, int]] = {}
        marks: dict[int, Gtk.TextMark] = {}

        for i in running_order(slide_info):
            info = slide_info[i]
            start = buf.get_end_iter().get_offset()
            title = slide_title(info, i)
            heading = (f"{numbers[i]} · {title}" if i in numbers
                       else _("Skipped · {title}").format(title=title))
            self._insert_block(buf, heading, "heading")
            marks[i] = buf.create_mark(None, buf.get_iter_at_offset(start), True)

            blocks = parse_script(info.get("notes", ""))
            if not blocks:
                # Named, not left blank.  A slide with nothing to say is a
                # fact about the talk, and in a running script it reads as
                # one line rather than as an empty pane.
                self._insert_block(buf, _("— nothing scripted —"), "placeholder")
            for block in blocks:
                self._insert_block(buf, block.text,
                                   self._BLOCK_TAGS.get(block.kind, "para"),
                                   block.spans)

            ranges[i] = start, buf.get_end_iter().get_offset()

        self._ranges = [ranges[i] for i in range(len(slide_info))]
        self._marks  = [marks[i] for i in range(len(slide_info))]

    def _insert_block(self, buf, text: str, tag: str, spans=()) -> None:
        """Append one block, tagged as itself and under its emphasis spans."""
        off = buf.get_end_iter().get_offset()
        buf.insert(buf.get_end_iter(), text + "\n")
        buf.apply_tag_by_name(
            tag, buf.get_iter_at_offset(off),
            buf.get_iter_at_offset(off + len(text)),
        )
        for span in spans:
            buf.apply_tag_by_name(
                span.style,
                buf.get_iter_at_offset(off + span.start),
                buf.get_iter_at_offset(off + span.end),
            )

    def focus_slide(self, index: int) -> None:
        """Light this slide's section of the script and dim the rest."""
        if not self._ranges or not (0 <= index < len(self._ranges)):
            return
        buf = self.get_buffer()
        dim = buf.get_tag_table().lookup("dim")
        buf.remove_tag(dim, buf.get_start_iter(), buf.get_end_iter())

        lo, hi = self._ranges[index]
        if lo > 0:
            buf.apply_tag(dim, buf.get_start_iter(),
                          buf.get_iter_at_offset(lo))
        end = buf.get_end_iter()
        if hi < end.get_offset():
            buf.apply_tag(dim, buf.get_iter_at_offset(hi), end)

        # Near the top, but not at it: a line or two of what was just said
        # is the cheapest way to know you are in the right place.
        self.scroll_to_mark(
            self._marks[index], 0.0, True, 0.0, 0.10
        )
