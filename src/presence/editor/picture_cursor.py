"""
picture_cursor.py — The picture the cursor is on.

The inspector shows a picture's settings while the writer is on its tag, and
writes them back into that tag.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from ..slides.image_attrs import (IMAGE_ATTRS_GROUP, IMAGE_WITH_ATTRS_RE,
                                  parse_attrs)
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

    def _image_on_line(self, line_no: int) -> re.Match | None:
        """
        The image tag on *line_no*, or None.

        Returns the regex match against the line's own text, so the caller
        gets the alt text, the source, any attribute block, and the offsets
        of each within the line — which is what the write-back needs to
        replace exactly the tag and nothing around it.
        """
        ok, line_start = self._buffer.get_iter_at_line(line_no)
        if not ok:
            return None
        line_end = line_start.copy()
        line_end.forward_to_line_end()
        line_text = self._buffer.get_text(line_start, line_end, True)
        return IMAGE_WITH_ATTRS_RE.search(line_text)

    def check(self, force: bool = False) -> None:
        """
        Report the picture the cursor is in, if that has changed.

        Cheap enough for the cursor poll to call on every tick: it reads one
        line and only reports when the answer moved, which is the same shape
        as SlideBlocks.mark().  *force* reports even when the line has not
        changed, which is what a click wants — clicking the picture
        you are already on should still open its settings.
        """
        if self.report is None:
            return

        line_no = self._text.cursor().get_line()
        m = self._image_on_line(line_no)

        if m is None:
            if self._last_line != -1:
                self._last_line = -1
                self.report(None, "", -1)
            return

        if line_no == self._last_line and not force:
            return
        self._last_line = line_no

        block = m.group(IMAGE_ATTRS_GROUP)
        self.report(parse_attrs(block or ""),
                               m.group(1).strip(), line_no)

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
        m = self._image_on_line(line_no)
        if m is None:
            return False

        tag = m.group(0)
        # Everything up to the opening brace, when there was one.
        bare = (tag if m.group(IMAGE_ATTRS_GROUP) is None
                else tag[:m.start(IMAGE_ATTRS_GROUP) - m.start() - 1])
        new_tag = f"{bare}{{{block}}}" if block else bare
        if new_tag == tag:
            return False

        ok, start = self._buffer.get_iter_at_line(line_no)
        if not ok:
            return False
        start.forward_chars(m.start())
        end = start.copy()
        end.forward_chars(len(tag))
        offset = start.get_offset()
        self._buffer.begin_user_action()
        try:
            self._buffer.delete(start, end)
            self._buffer.insert(self._buffer.get_iter_at_offset(offset), new_tag)
        finally:
            self._buffer.end_user_action()
        return True
