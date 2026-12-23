"""
markup_tags.py — Dividers, steps and picture tags, coloured as you type.

These are the buffer's own tags rather than the colour scheme's, so they are
recoloured here when the system style changes.  A keystroke re-tags the lines
it touched and not the document.
"""

from __future__ import annotations

import re

from ..model import Deck
from .buffer_text import BufferText
from .colours import ensure_tag, tag_colour

# Blank space opened above and below a separator line.  The band's rule is
# drawn in the upper half of it, clear of the "---" glyphs.
SEP_SPACE = 16
# The same for a "+++" step marker: half as much, because it divides a slide
# rather than the deck.
STEP_SPACE = 8

_IMAGE_TAGS = ("presence-img-punct", "presence-img-desc",
               "presence-img-src", "presence-img-attrs")


class MarkupTags:
    """Tags the lines that make a Markdown file a deck."""

    # Matches the full Markdown image tag so we can colour sub-spans:
    #   group 1 — "!["          punctuation
    #   group 2 — alt text      the description, and only ever that
    #   group 3 — "]("          punctuation
    #   group 4 — src path      (file path or URL)
    #   group 5 — ")"           punctuation
    #   group 6 — {…}           the attribute block, where there is one
    _IMAGE_RE = re.compile(
        r'(!\[)'          # group 1: opening punctuation
        r'([^\]]*)'       # group 2: alt text — a description
        r'(\]\()'         # group 3: middle punctuation
        r'([^)\s"\']+)'   # group 4: src path
        r'(\))'           # group 5: closing punctuation
        r'(\{[^}\n]*\})?', # group 6: what this picture was told
    )

    def __init__(self, text: BufferText) -> None:
        self._text   = text
        self._buffer = text.buffer
        # The divider and step lines as last tagged, and the line count then,
        # so an edit that changes which lines are dividers elsewhere — opening
        # a code fence, say — re-tags those lines too.
        self._marked: tuple[frozenset, frozenset, int] = (frozenset(), frozenset(), 0)
        #: The lines the last edit touched, for the slide wash, which runs
        #: after this on the same change.  None once it has taken them.
        self.edited_lines: tuple[int, int] | None = None

    def recolour(self) -> None:
        """
        Create the tags, or give them the colours of the system style.

        Called again whenever that style changes.
        """
        buf = self._buffer
        # The drawn band is what marks a slide boundary, so the "---" is a
        # quiet reminder that this is still Markdown you can edit.  It stays
        # visible, because hiding it would mean invisible text the cursor can
        # fall into.  The line spacing is what the band occupies: without it
        # the rule would strike through the characters.
        ensure_tag(buf, "presence-separator",
                   pixels_above_lines=SEP_SPACE, pixels_below_lines=SEP_SPACE)
        ensure_tag(buf, "presence-step",
                   pixels_above_lines=STEP_SPACE, pixels_below_lines=STEP_SPACE)
        ensure_tag(buf, "presence-img-punct")
        ensure_tag(buf, "presence-img-desc")
        ensure_tag(buf, "presence-img-src", style=2)    # Pango.Style.ITALIC
        # The {…} block is its own colour, and not italic: everything else in
        # the tag names the picture, and this is what the writer decided.
        ensure_tag(buf, "presence-img-attrs")
        for name in ("presence-separator", "presence-step", *_IMAGE_TAGS):
            ensure_tag(buf, name).set_property("foreground", tag_colour(name))
        self.retag()

    def retag_changed(self, *_args) -> None:
        """
        Re-tag the lines the last edit touched, and any line it turned into
        a divider or out of one somewhere else.

        Typing on a line usually changes only that line.  But opening a code
        fence turns every ``---`` below it into plain text, and the tags have
        to follow.  So the divider lines as they read now are compared with
        the ones tagged before, moved by however many lines the edit added
        or took away, and only the lines that differ are re-tagged.
        """
        dirty = self._text.take_dirty()
        # The slide wash runs on this same signal, after this handler, and
        # repaints just these lines when the slide under the cursor is the
        # one it already washed.  An edit nobody described gets all of them.
        self.edited_lines = (dirty if dirty is not None
                             else (0, self._buffer.get_line_count() - 1))
        if dirty is None:
            self.retag(0, None)      # nobody said what: all of it
            return
        self.retag(*dirty)

        first, last = dirty
        old_seps, old_steps, old_count = self._marked
        shift = self._buffer.get_line_count() - old_count

        def moved(lines: frozenset) -> set:
            return {ln if ln < first else ln + shift
                    for ln in lines if ln < first or ln + shift > last}

        deck = self._text.deck()
        flipped = ((moved(old_seps) ^ deck.separator_lines)
                   | (moved(old_steps) ^ deck.step_marker_lines))
        for ln in sorted(flipped):
            if not first <= ln <= last:
                self.retag(ln, ln, images=False)
        self._note_marked(deck)

    def _note_marked(self, deck: Deck) -> None:
        """Remember which lines are tagged as dividers and steps now."""
        self._marked = (deck.separator_lines, deck.step_marker_lines,
                        self._buffer.get_line_count())

    def retag(self, first: int = 0, last: int | None = None, *,
              separators: bool = True, images: bool = True) -> None:
        """
        Tag the ``---`` / ``+++`` lines and the picture tags in lines
        *first*..*last* (``None`` is the last line), clearing what was there.

        Works off the cached text and character offsets, so the buffer is
        asked for iterators only where a tag is actually applied.  A buffer
        whose text does not split into the lines GTK counts is left as it is,
        since there is no way to say which line is which.

        Which lines are dividers and steps is the document model's answer
        (``model.parse_deck``), so a ``---`` in a code block is left as plain
        text.
        """
        buf = self._buffer
        table = buf.get_tag_table()
        sep_tag  = table.lookup("presence-separator") if separators else None
        step_tag = table.lookup("presence-step")      if separators else None
        img_tags = [table.lookup(n) for n in _IMAGE_TAGS] if images else []
        if sep_tag is None:
            step_tag = None             # the two come and go together
        if not images or not all(img_tags):
            img_tags = []
        if sep_tag is None and not img_tags:
            return

        n = buf.get_line_count()
        lines = self._text.read().split("\n")
        last = n - 1 if last is None else min(last, n - 1)
        first = max(first, 0)
        if len(lines) != n or first > last:
            return                      # lines GTK counts and \n does not
        total = buf.get_char_count()

        def at(offset: int):
            return buf.get_iter_at_offset(offset)

        def line_start(i: int) -> int | None:
            ok, it = buf.get_iter_at_line(i)
            return it.get_offset() if ok else None

        def clear(tags, lo: int, hi: int) -> int | None:
            """Clear *tags* from lines lo..hi, terminators included."""
            base = line_start(lo)
            if base is None:
                return None
            stop = min(base + sum(len(t) + 1 for t in lines[lo:hi + 1]), total)
            for tag in tags:
                if tag is not None:
                    buf.remove_tag(tag, at(base), at(stop))
            return base

        if sep_tag is not None:
            deck = self._text.deck()
            seps, steps = deck.separator_lines, deck.step_marker_lines
            offset = clear((sep_tag, step_tag), first, last)
            if offset is not None:
                for i in range(first, last + 1):
                    end = offset + len(lines[i])
                    if i in seps:
                        buf.apply_tag(sep_tag, at(offset), at(end))
                    elif i in steps and step_tag is not None:
                        buf.apply_tag(step_tag, at(offset), at(end))
                    offset += len(lines[i]) + 1
            if first == 0 and last == n - 1:
                self._note_marked(deck)

        if img_tags:
            base = clear(img_tags, first, last)
            if base is not None:
                punct_tag, desc_tag, src_tag, attrs_tag = img_tags
                block = "\n".join(lines[first:last + 1])
                for m in self._IMAGE_RE.finditer(block):
                    # Colour ![ and ]( and ) as punctuation
                    for g in (1, 3, 5):
                        buf.apply_tag(punct_tag, at(base + m.start(g)),
                                      at(base + m.end(g)))
                    # The src path
                    buf.apply_tag(src_tag, at(base + m.start(4)),
                                  at(base + m.end(4)))
                    # The alt text is a plain description, so it colours as
                    # one span — what this picture was told is in the block
                    # after the tag, and colours as its own thing so the two
                    # never read as one.
                    if block[m.start(2):m.end(2)].strip():
                        buf.apply_tag(desc_tag, at(base + m.start(2)),
                                      at(base + m.end(2)))
                    if m.group(6):
                        buf.apply_tag(attrs_tag, at(base + m.start(6)),
                                      at(base + m.end(6)))
