"""
slide_ops.py — Moving, duplicating and deleting a slide in the document text.

Every operation answers with a :class:`SlideEdit`: one range of the document
and what replaces it.  Nothing outside that range is read back, rewritten or
re-joined, so the writer's separators, blank lines and frontmatter stay exactly
as they typed them, and the editor can apply the edit as a single undo step
without disturbing a character of any other slide.

That is the point of the module.  Reordering by splitting the document into
slides and joining them again with a fixed separator rewrites every slide's
neighbourhood — and the line numbers everything else keeps (folds, bands, the
cursor) with it.  Here a slide is a span of the text, found by
:func:`~presence.slides.utils.compute_slide_offsets`, and the text *between*
two spans — the blank lines and the ``---`` — is left where it is while the
spans trade places.

Pure strings, no GTK: the CLI and the tests can use it.
"""

from __future__ import annotations

from dataclasses import dataclass

from .frontmatter import parse_frontmatter
from .splitter import split_slides
from .utils import compute_slide_offsets

#: What goes between two slides when there is no neighbour to copy it from.
DEFAULT_GAP = "\n\n---\n\n"


@dataclass(frozen=True)
class SlideEdit:
    """Replace characters ``start`` up to ``end`` with ``text``."""

    start: int
    end: int
    text: str
    #: Where the cursor goes, as an offset into the document *after* the edit.
    cursor: int
    #: The index the slide the cursor is in has afterwards.
    slide: int


def apply_edit(text: str, edit: SlideEdit) -> str:
    """The document as it reads once *edit* has been made."""
    return text[:edit.start] + edit.text + text[edit.end:]


def slide_spans(text: str) -> "list[tuple[int, int]] | None":
    """
    Where each slide's own text lies: ``(start, end)`` offsets, one per slide.

    The text between one span's end and the next one's start is the separator
    and the blank lines round it.  ``None`` when a slide cannot be found where
    the document model says it is — better to refuse an edit than to cut the
    wrong characters.
    """
    _meta, body = parse_frontmatter(text)
    slides = split_slides(body)
    offsets = compute_slide_offsets(text)
    if len(slides) != len(offsets):
        return None
    spans = []
    previous_end = 0
    for slide, start in zip(slides, offsets):
        end = start + len(slide)
        if start < previous_end or text[start:end] != slide:
            return None
        spans.append((start, end))
        previous_end = end
    return spans


def slide_at(text: str, offset: int) -> int:
    """
    The index of the slide holding character *offset*.

    The separator and blank lines after a slide belong to it, and anything
    before the first slide — frontmatter, a blank line — belongs to the first.
    """
    spans = slide_spans(text)
    if not spans:
        return 0
    index = 0
    for i, (start, _end) in enumerate(spans):
        if start <= offset:
            index = i
    return index


def _cursor_in(text: str, spans, index: int, cursor: "int | None",
               new_start: int) -> int:
    """Where a cursor that was in slide *index* lands once the slide starts at *new_start*."""
    start, end = spans[index]
    last = index + 1 == len(spans)
    limit = len(text) if last else spans[index + 1][0] - 1
    if cursor is None or not start <= cursor <= limit:
        return new_start
    # The separator and blank lines after the slide count as its end.
    return new_start + min(cursor - start, end - start)


def move_slide(text: str, index: int, delta: int,
               cursor: "int | None" = None) -> "SlideEdit | None":
    """
    Swap slide *index* with its neighbour, one place up (``-1``) or down
    (``+1``).

    The two slides' text trade places; the separator between them stays where
    it is.  ``None`` when there is nowhere to go.
    """
    spans = slide_spans(text)
    other = index + delta
    if (spans is None or delta not in (-1, 1)
            or not 0 <= index < len(spans) or not 0 <= other < len(spans)):
        return None

    earlier, later = sorted((index, other))
    (a0, a1), (b0, b1) = spans[earlier], spans[later]
    gap = text[a1:b0]
    first, second = text[a0:a1], text[b0:b1]

    # The moved slide is the later one when going up, and starts where the
    # earlier one did; going down it is the earlier one and comes second.
    new_start = a0 if delta < 0 else a0 + len(second) + len(gap)
    return SlideEdit(
        start=a0, end=b1, text=second + gap + first,
        cursor=_cursor_in(text, spans, index, cursor, new_start),
        slide=other,
    )


def duplicate_slide(text: str, index: int,
                    cursor: "int | None" = None) -> "SlideEdit | None":
    """
    Copy slide *index* in just after itself.

    The copy is set off by the separator that already follows the slide, so a
    deck written with its own spacing keeps it; the last slide has none to
    copy and gets :data:`DEFAULT_GAP`.
    """
    spans = slide_spans(text)
    if spans is None or not 0 <= index < len(spans):
        return None
    start, end = spans[index]
    gap = text[end:spans[index + 1][0]] if index + 1 < len(spans) else DEFAULT_GAP
    copy_start = end + len(gap)
    return SlideEdit(
        start=end, end=end, text=gap + text[start:end],
        cursor=_cursor_in(text, spans, index, cursor, copy_start),
        slide=index + 1,
    )


def delete_slide(text: str, index: int) -> "SlideEdit | None":
    """
    Remove slide *index* and one of the separators beside it.

    The only slide is not deleted — a deck with no slides is not a deck.
    """
    spans = slide_spans(text)
    if spans is None or len(spans) < 2 or not 0 <= index < len(spans):
        return None
    start, end = spans[index]
    if index + 1 < len(spans):
        # Take the separator after it: the slide behind slides into its place.
        return SlideEdit(start=start, end=spans[index + 1][0], text="",
                         cursor=start, slide=index)
    # The last slide takes the separator before it.
    before = spans[index - 1][1]
    return SlideEdit(start=before, end=end, text="", cursor=before,
                     slide=index - 1)
