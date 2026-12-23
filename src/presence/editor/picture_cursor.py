"""
picture_cursor.py — The picture the cursor is on.

The inspector shows a picture's settings while the writer is on its tag, and
writes them back into that tag.
"""

from __future__ import annotations

from collections.abc import Callable

from ..slides.image_attrs import parse_attrs
from ..slides.syntax import Picture
from .buffer_text import BufferText


class PictureCursor:
    """Reports the picture under the cursor, and rewrites its settings."""

    def __init__(self, text: BufferText) -> None:
        self._text   = text
        self._buffer = text.buffer
        #: Called with (attrs, description, line) when the cursor is inside
        #: an image tag, and (None, "", -1) when it leaves one.
        self.report: Callable[[dict | None, str, int], None] | None = None
        # The line the last reported picture was on, so moving about within
        # one image tag does not re-report it, and -1 for "not on a picture".
        self._last_line: int = -1

    def _image_on_line(self, line_no: int) -> Picture | None:
        """
        The picture tag on *line_no*, by its place in the document, or None.

        A tag inside code is not a picture, so it has no settings to show.
        """
        ok, start = self._buffer.get_iter_at_line(line_no)
        if not ok:
            return None
        end = start.copy()
        if not end.ends_line():
            end.forward_to_line_end()
        found = self._text.deck().pictures_between(start.get_offset(),
                                                   end.get_offset())
        return found[0] if found else None

    def check(self, force: bool = False) -> None:
        """
        Report the picture the cursor is in, if that has changed.

        Cheap enough for the cursor poll to call on every tick: the deck is
        read once per edit however often this asks, and it only reports when
        the answer moved, which is the same shape as SlideBlocks.mark().
        *force* reports even when the line has not changed, which is what a
        click wants — clicking the picture you are already on should still
        open its settings.
        """
        if self.report is None:
            return

        line_no = self._text.cursor().get_line()
        picture = self._image_on_line(line_no)

        if picture is None:
            if self._last_line != -1:
                self._last_line = -1
                self.report(None, "", -1)
            return

        if line_no == self._last_line and not force:
            return
        self._last_line = line_no

        text = self._text.read()
        block = text[slice(*picture.attrs_span)] if picture.attrs_span else ""
        self.report(parse_attrs(block),
                    text[slice(*picture.alt_span)].strip(), line_no)

    def write_attrs(self, line_no: int, block: str) -> bool:
        """
        Write *block* onto the image tag on *line_no*.

        The one place the attribute syntax is written into a document.  An
        empty *block* removes it, which is how a picture is handed back to
        the automatic layout rather than being pinned to the values that
        layout happens to have chosen today.

        A ranged edit, not a whole-buffer replace: the panel writes on every
        slider step, and replacing the buffer would throw away the cursor and
        the scroll position each time.  One user action, so one slider move is
        one undo.  Returns whether anything changed.
        """
        picture = self._image_on_line(line_no)
        if picture is None:
            return False

        text = self._text.read()
        new_block = f"{{{block}}}" if block else ""
        if new_block == text[picture.tag_end:picture.end]:
            return False
        new_tag = text[picture.start:picture.tag_end] + new_block

        start = self._buffer.get_iter_at_offset(picture.start)
        end   = self._buffer.get_iter_at_offset(picture.end)
        offset = picture.start
        self._buffer.begin_user_action()
        try:
            self._buffer.delete(start, end)
            self._buffer.insert(self._buffer.get_iter_at_offset(offset), new_tag)
        finally:
            self._buffer.end_user_action()
        return True
