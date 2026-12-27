"""
buffer_text.py — A buffer's text, read once per edit however many ask.

Bands, tags, the slide wash and the change signal all want the text on the
same keystroke.  This follows every edit, so it can hand out one copy, one
reading of the deck in it, and the lines the edit touched.
"""

from __future__ import annotations

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from ..handlers import Weakly, connect
from ..model import Deck, parse_deck


class BufferText:
    """The words in *buffer*, and the deck they make."""

    def __init__(self, buffer: Gtk.TextBuffer) -> None:
        self.buffer = buffer
        self._deck: Deck | None = None
        # Counts every edit, and is what the cached text is keyed on.
        self._edit_rev: int = 0
        self._text_cache: tuple[int, str] | None = None
        self._dirty: tuple[int, int] | None = None
        # insert-text and delete-range are the only two things that can
        # change the text, and both say where before the buffer moves.
        connect(buffer, "insert-text",  self._on_insert_text)
        connect(buffer, "delete-range", self._on_delete_range)
        # After the default handler too: anyone who reads the text between the
        # first notice and the edit itself would otherwise leave the cache
        # holding text that is about to be wrong.
        buffer.connect_after("insert-text", Weakly(self._on_edit_done))
        buffer.connect_after("delete-range", Weakly(self._on_edit_done))

    def read(self) -> str:
        """
        The whole buffer, read once per edit however many callers ask.

        The change signal, the band scan and the image-tag scan all ask for
        it on the same keystroke.  Every edit moves ``_edit_rev``, so a cached
        copy is only ever handed out for the text it was read from.
        """
        cached = self._text_cache
        if cached is not None and cached[0] == self._edit_rev:
            return cached[1]
        start = self.buffer.get_start_iter()
        end   = self.buffer.get_end_iter()
        text  = self.buffer.get_text(start, end, True)
        self._text_cache = (self._edit_rev, text)
        return text

    def deck(self) -> Deck:
        """The document as it reads now: its settings and its slides."""
        text = self.read()
        if self._deck is None or self._deck.text != text:
            self._deck = parse_deck(text)
        return self._deck

    def first_body_line(self) -> int:
        """
        First line that is not part of the YAML frontmatter.

        An image dropped into the frontmatter block silently breaks the
        document's title, theme and ratio, so nothing is ever inserted above
        this line.
        """
        settings = self.deck().settings_lines
        return settings[1] + 1 if settings else 0

    def cursor(self) -> Gtk.TextIter:
        """Where the insertion cursor is."""
        return self.buffer.get_iter_at_mark(self.buffer.get_insert())

    # ── What an edit touched ──────────────────────────────────────────────────

    def take_dirty(self) -> tuple[int, int] | None:
        """
        The first and last line edited since this was last asked.

        None when nothing said: a buffer changed in a way nobody described.
        """
        dirty, self._dirty = self._dirty, None
        return dirty

    def _mark_dirty(self, first: int, last: int) -> None:
        """Note that lines *first*..*last* are not what they were."""
        self._edit_rev += 1
        if self._dirty is None:
            self._dirty = (first, last)
        else:
            self._dirty = (min(self._dirty[0], first),
                           max(self._dirty[1], last))

    def _on_insert_text(self, _buffer, location, text: str, length: int) -> None:
        # The new text spans one line more than it has newlines, starting on
        # the line it lands on.  *length* is in bytes and may stop short of
        # the string; count only what is really inserted.
        if length is not None and 0 <= length < len(text.encode()):
            text = text.encode()[:length].decode(errors="ignore")
        first = location.get_line()
        self._mark_dirty(first, first + text.count("\n"))

    def _on_delete_range(self, _buffer, start, _end) -> None:
        # Whatever is deleted, what is left of it is the one line the start
        # was on: the lines after it only move.
        line = start.get_line()
        self._mark_dirty(line, line)

    def _on_edit_done(self, *_args) -> None:
        self._edit_rev += 1
