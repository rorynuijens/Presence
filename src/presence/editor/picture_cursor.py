"""
picture_cursor.py — The picture the cursor is on.

The inspector shows a picture's description and settings while the writer is
on its tag, and writes them back into that tag.
"""

from __future__ import annotations

from collections.abc import Callable
from os.path import commonprefix

from ..slides.image_attrs import (description_of, format_description,
                                  parse_attrs)
from ..slides.syntax import Picture
from .buffer_text import BufferText


#: A picture's place in the document: its line, and which one on that line.
Place = tuple[int, int]


class PictureCursor:
    """Reports the picture under the cursor, and rewrites its settings."""

    def __init__(self, text: BufferText) -> None:
        self._text   = text
        self._buffer = text.buffer
        #: Called with (attrs, description, place) when the cursor is on a
        #: line with a picture, and (None, "", None) when it leaves one.
        self.report: Callable[[dict | None, str, Place | None], None] | None = None
        #: Called with (attrs, description) when the tag of the picture last
        #: reported now says something else, as after typing in it.
        self.edited: Callable[[dict, str], None] | None = None
        # Where the last reported picture is, so moving about within one
        # image tag does not re-report it, and None for "not on a picture".
        self._last: Place | None = None
        # What its tag said then: the description and the block.
        self._said = ("", "")

    def _images_on_line(self, line_no: int) -> list[Picture]:
        """
        The picture tags on *line_no*, by their place in the document.

        A tag inside code is not a picture, so it has no settings to show.
        """
        ok, start = self._buffer.get_iter_at_line(line_no)
        if not ok:
            return []
        end = start.copy()
        if not end.ends_line():
            end.forward_to_line_end()
        return self._text.deck().pictures_between(start.get_offset(),
                                                  end.get_offset())

    def check(self, force: bool = False) -> None:
        """
        Report the picture the cursor is in, if that has changed.

        Cheap enough to call every time the cursor moves: the deck is read
        once per edit however often this asks, and it only reports when
        the answer moved, which is the same shape as SlideBlocks.mark().
        Between two pictures on one line it is the nearer one.
        *force* reports even when the picture is the same, which is what a
        click wants — clicking the picture you are already on should still
        open its settings.
        """
        if self.report is None:
            return

        cursor = self._text.cursor()
        at, line_no = cursor.get_offset(), cursor.get_line()
        pictures = self._images_on_line(line_no)

        if not pictures:
            if self._last is not None:
                self._last = None
                self.report(None, "", None)
            return

        def distance(i: int) -> int:
            return max(pictures[i].start - at, at - pictures[i].end, 0)

        nearest = min(range(len(pictures)), key=distance)
        place, says = (line_no, nearest), self._says(pictures[nearest])
        same = place == self._last
        if same and says == self._said and not force:
            return
        self._last, self._said = place, says

        description, block = description_of(says[0]), parse_attrs(says[1])
        if force or not same:
            self.report(block, description, place)
        elif self.edited is not None:
            self.edited(block, description)

    def _says(self, picture: Picture) -> tuple[str, str]:
        """The description and the block in the tag of *picture*."""
        text = self._text.read()
        return (text[slice(*picture.alt_span)],
                text[slice(*picture.attrs_span)] if picture.attrs_span else "")

    def _wrote(self, place: Place) -> None:
        """What the panel wrote at *place* is no news to the panel."""
        pictures = self._images_on_line(place[0])
        if place == self._last and place[1] < len(pictures):
            self._said = self._says(pictures[place[1]])

    def write_attrs(self, place: Place, block: str) -> bool:
        """
        Write *block* onto the image tag at *place*.

        The one place the attribute syntax is written into a document.  An
        empty *block* removes it, which is how a picture is handed back to
        the automatic layout rather than being pinned to the values that
        layout happens to have chosen today.

        A ranged edit, not a whole-buffer replace: the panel writes on every
        slider step, and replacing the buffer would throw away the cursor and
        the scroll position each time.  One user action, so one slider move is
        one undo.  Returns whether anything changed.
        """
        line_no, nth = place
        pictures = self._images_on_line(line_no)
        if nth >= len(pictures):
            return False
        picture = pictures[nth]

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
        self._wrote(place)
        return True

    def write_description(self, place: Place, words: str) -> bool:
        """
        Make *words* the description of the picture at *place*.

        Only the letters that differ are touched.  GTK joins letters that
        follow each other, so typing in the panel is undone a word at a time,
        as typing in the text is.  Returns whether anything changed.
        """
        line_no, nth = place
        pictures = self._images_on_line(line_no)
        if nth >= len(pictures):
            return False
        start, end = pictures[nth].alt_span
        old, new = self._text.read()[start:end], format_description(words)
        if new == old:
            return False

        same = len(commonprefix([old, new]))
        after = len(commonprefix([old[same:][::-1], new[same:][::-1]]))
        start, end = start + same, end - after
        added = new[same:len(new) - after]
        self._buffer.begin_user_action()
        try:
            if start < end:
                self._buffer.delete(self._buffer.get_iter_at_offset(start),
                                    self._buffer.get_iter_at_offset(end))
            if added:
                self._buffer.insert(self._buffer.get_iter_at_offset(start), added)
        finally:
            self._buffer.end_user_action()
        self._wrote(place)
        return True
