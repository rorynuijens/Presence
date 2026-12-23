"""
slide_blocks.py — Which slide the cursor is in, and showing it.

The slide you are in is washed with a faint tint, or, in focus mode, every
other one is dimmed.  Where the slides are comes from the document model, the
reading the strip and the build use.
"""

from __future__ import annotations

from collections.abc import Callable

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk

from .buffer_text import BufferText
from .colours import ensure_tag, is_dark, tag_colour

# Invalidation value for the cached current-slide range.  Not None: None is a
# real answer (the cursor is in no slide), and comparing a stale None against
# a fresh one would skip the repaint that clears the previous marking.
NO_BLOCK: tuple[int, int] = (-1, -1)


class SlideBlocks:
    """The slides' boundaries, and the one block marked among them."""

    def __init__(self, text: BufferText,
                 redraw: Callable[[], None] = lambda: None) -> None:
        self._text   = text
        self._buffer = text.buffer
        # Told when what is drawn over the text has to be drawn again.
        self._redraw = redraw
        #: (slide number, divider line, title) for the band at each boundary.
        self.sep_bands: list[tuple[int, int, str]] = []
        #: Lines holding a "+++", drawn as a lighter rule inside the slide.
        self.step_bands: list[int] = []
        # The block marked now, so nothing is repainted while the cursor
        # stays within it.
        self._tinted: tuple[int, int] | None = NO_BLOCK
        self._focus_mode: bool = False
        #: The lit range while focus mode is on, None while it is off.  What
        #: is drawn over the text fades outside it.
        self.focus_range: tuple[int, int] | None = None

    def rescan(self, touched: tuple[int, int] | None = None) -> None:
        """
        Read where the slides are, and mark the one the cursor is in.

        A ``---`` inside a code block or a longer rule like ``-----`` is no
        boundary, just as it splits no slide.  The first slide has a band only
        when the settings block's closing ``---`` sits above it.

        *touched* is the lines an edit just rewrote.  They may have lost their
        wash or gained one, so they are repainted even when the block itself
        has not moved.
        """
        deck = self._text.deck()
        self.sep_bands = [(slide.index + 1, slide.opening_line, slide.title)
                          for slide in deck.slides if slide.opening_line >= 0]
        self.step_bands = sorted(deck.step_marker_lines)
        self._redraw()
        self.mark(touched)

    # ── The two tags ──────────────────────────────────────────────────────────

    def recolour(self) -> None:
        """
        Create the wash and the dim, or colour them for the system style.

        The wash is a paragraph background, which spans the full line and
        paints beneath the text, and is deliberately faint: anything stronger
        would compete with what you are reading.  It lightens a dark sheet and
        darkens a light one.

        The dim is an opaque grey rather than a translucent one, because
        flattening the syntax colours is the point: text outside the slide you
        are writing should read as one quiet block.  Far enough from the
        background to stay legible, since focus mode hides nothing.
        """
        rgba = Gdk.RGBA()
        wash = ensure_tag(self._buffer, "presence-current-slide")
        rgba.parse("rgba(255,255,255,0.05)" if is_dark() else "rgba(0,0,0,0.04)")
        wash.set_property("paragraph-background-rgba", rgba)
        dim = ensure_tag(self._buffer, "presence-unfocused")
        rgba.parse(tag_colour("presence-unfocused"))
        dim.set_property("foreground-rgba", rgba)
        self._tinted = NO_BLOCK      # force a repaint at the new colours

    # ── Which block ───────────────────────────────────────────────────────────

    def slide_block(self, line_no: int) -> tuple[int, int] | None:
        """
        The divider-to-divider line range containing *line_no*.

        Returns None inside the frontmatter, which belongs to no slide.  The
        dividers themselves stay untinted so each slide reads as its own
        block with the band sitting in the gap between.
        """
        last = self._buffer.get_line_count() - 1
        bands = self.sep_bands
        if not bands:
            return (0, last)           # one slide, no separators

        seps = [sep for _num, sep, _title in bands]
        idx = -1
        for i, sep in enumerate(seps):
            if sep <= line_no:
                idx = i
            else:
                break

        if idx == -1:
            # Above every band: frontmatter when band 1 opens slide 1,
            # otherwise the first slide of a document without frontmatter.
            if bands[0][0] == 1:
                return None
            return (0, max(0, seps[0] - 1))

        start = seps[idx] + 1
        end = (seps[idx + 1] - 1) if idx + 1 < len(seps) else last
        return (start, end) if start <= end else None

    def focus_block(self, line_no: int) -> tuple[int, int] | None:
        """
        The block focus mode keeps lit, which is not quite the washed one.

        slide_block() returns None in the frontmatter because the
        frontmatter is not a slide and washing it as one would lie.  Focus
        mode asks a different question — what am I editing — and there the
        frontmatter is a perfectly good answer, so it gets lit like any
        other block rather than dimming the whole document.
        """
        bands = self.sep_bands
        if bands and bands[0][0] == 1 and 0 <= line_no < bands[0][1]:
            # Stop before the closing fence: it opens slide 1, and dividers
            # belong to no block, exactly as the wash treats them.
            return (0, bands[0][1] - 1)
        return self.slide_block(line_no)

    # ── Marking it ────────────────────────────────────────────────────────────

    def mark(self, touched: tuple[int, int] | None = None) -> None:
        """
        Mark the block the cursor is in.

        Two ways of saying the same thing, and only ever one at a time: the
        wash tints the block you are in, focus mode takes the contrast out
        of every other one.  Painting both would say it twice.

        When the block is where it was, nothing is repainted, except the
        lines in *touched* (a first and last line) that an edit just
        rewrote.  Only when the block moves is the whole buffer repainted.
        """
        if self._buffer.get_tag_table().lookup("presence-current-slide") is None:
            return

        line  = self._text.cursor().get_line()
        block = (self.focus_block(line) if self._focus_mode
                 else self.slide_block(line))
        if block == self._tinted:
            if touched is not None:
                self._paint(block, *touched)
            return
        self.repaint(block)

    def repaint(self, block: tuple[int, int] | None) -> None:
        """Mark *block* and nothing else, over the whole buffer."""
        self._tinted = block
        self.focus_range = block if self._focus_mode else None
        self._paint(block, 0, self._buffer.get_line_count() - 1)
        # The bands and fold rules fade with the text they annotate.
        self._redraw()

    def _paint(self, block: tuple[int, int] | None,
               first: int, last: int) -> None:
        """
        Paint the wash or the focus dim on lines *first* to *last* only.

        The wash covers the block's lines; the dim covers every line outside
        them.  Each covers whole lines, newline included, so a range ends at
        the start of the line after it.  A range on a trailing empty line
        that ended at that line's own end would be empty and paint nothing.
        """
        table = self._buffer.get_tag_table()
        wash = table.lookup("presence-current-slide")
        dim = table.lookup("presence-unfocused")
        last_line = self._buffer.get_line_count() - 1
        first = max(0, first)
        last = min(last, last_line)
        if first > last:
            return

        def iters(lo: int, hi: int):
            _ok, start = self._buffer.get_iter_at_line(lo)
            if hi < last_line:
                _ok, end = self._buffer.get_iter_at_line(hi + 1)
            else:
                end = self._buffer.get_end_iter()
            return start, end

        start, end = iters(first, last)
        if wash is not None:
            self._buffer.remove_tag(wash, start, end)
        if dim is not None:
            self._buffer.remove_tag(dim, start, end)
        if block is None:
            return

        if not self._focus_mode:
            lo, hi = max(first, block[0]), min(last, block[1])
            if wash is not None and lo <= hi:
                self._buffer.apply_tag(wash, *iters(lo, hi))
            return

        if dim is None:
            return
        # Syntax highlighting colours the same characters, and between two
        # tags the higher priority wins rather than the one applied last.
        # GtkSourceView creates its tags as it highlights, so the table
        # grows behind us and the top has to be re-taken every time.
        dim.set_priority(table.get_size() - 1)
        if first < block[0]:
            self._buffer.apply_tag(dim, *iters(first, min(last, block[0] - 1)))
        if last > block[1]:
            self._buffer.apply_tag(dim, *iters(max(first, block[1] + 1), last))

    def set_focus_mode(self, enabled: bool) -> None:
        """
        Dim every slide but the one the cursor is in.

        The wash inverted: instead of tinting the block you are working in,
        take the contrast away from the rest, so the slide you are writing
        is the only thing on the page at full strength.
        """
        enabled = bool(enabled)
        if enabled == self._focus_mode:
            return
        self._focus_mode = enabled
        self._tinted = NO_BLOCK      # both marks are recomputed from scratch
        self.mark()

    def get_focus_mode(self) -> bool:
        return self._focus_mode
