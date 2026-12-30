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
:func:`presence.model.parse_deck`, and the text *between*
two spans — the blank lines and the ``---`` — is left where it is while the
spans trade places.

Pure strings, no GTK: the CLI and the tests can use it.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..model import Slide, parse_deck
from . import skip, syntax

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


def slide_spans(text: str) -> list[tuple[int, int]]:
    """
    Where each slide's own text lies: ``(start, end)`` offsets, one per slide.

    The text between one span's end and the next one's start is the separator
    and the blank lines round it.
    """
    return parse_deck(text).spans


def slide_at(text: str, offset: int) -> int:
    """
    The index of the slide holding character *offset*.

    The separator and blank lines after a slide belong to it, and anything
    before the first slide — frontmatter, a blank line — belongs to the first.
    """
    return parse_deck(text).slide_at(offset)


def _cursor_in(text: str, spans, index: int, cursor: int | None,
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
               cursor: int | None = None) -> SlideEdit | None:
    """
    Swap slide *index* with its neighbour, one place up (``-1``) or down
    (``+1``).

    The two slides' text trade places; the separator between them stays where
    it is.  ``None`` when there is nowhere to go.
    """
    spans = slide_spans(text)
    other = index + delta
    if (delta not in (-1, 1)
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
                    cursor: int | None = None) -> SlideEdit | None:
    """
    Copy slide *index* in just after itself.

    The copy is set off by the separator that already follows the slide, so a
    deck written with its own spacing keeps it; the last slide has none to
    copy and gets :data:`DEFAULT_GAP`.
    """
    spans = slide_spans(text)
    if not 0 <= index < len(spans):
        return None
    start, end = spans[index]
    gap = text[end:spans[index + 1][0]] if index + 1 < len(spans) else DEFAULT_GAP
    copy_start = end + len(gap)
    return SlideEdit(
        start=end, end=end, text=gap + text[start:end],
        cursor=_cursor_in(text, spans, index, cursor, copy_start),
        slide=index + 1,
    )


def delete_slide(text: str, index: int) -> SlideEdit | None:
    """
    Remove slide *index* and one of the separators beside it.

    The only slide is not deleted — a deck with no slides is not a deck.
    """
    spans = slide_spans(text)
    if len(spans) < 2 or not 0 <= index < len(spans):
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


def move_slide_to(text: str, index: int, target: int) -> SlideEdit | None:
    """
    Move slide *index* so it becomes slide *target*, as a drag does.

    The slides between the two places each shift one along, and the
    separators stay where they were written: slide texts move, the gaps
    between them do not.  ``None`` when nothing would move.
    """
    spans = slide_spans(text)
    if (index == target or not 0 <= index < len(spans)
            or not 0 <= target < len(spans)):
        return None
    lo, hi = sorted((index, target))
    pieces = [text[a:b] for a, b in spans[lo:hi + 1]]
    gaps = [text[spans[i][1]:spans[i + 1][0]] for i in range(lo, hi)]
    pieces.insert(target - lo, pieces.pop(index - lo))

    out, cursor = [], spans[lo][0]
    for i, piece in enumerate(pieces):
        if lo + i == target:
            cursor = spans[lo][0] + sum(len(p) for p in out)
        out.append(piece)
        if i < len(gaps):
            out.append(gaps[i])
    return SlideEdit(start=spans[lo][0], end=spans[hi][1], text="".join(out),
                     cursor=cursor, slide=target)


def insert_slide(text: str, after: int, slide: str) -> SlideEdit:
    """
    Put *slide* in as a new slide just after slide *after*.

    It is set off by :data:`DEFAULT_GAP` and nothing else in the document
    moves.  ``after`` of -1 puts it first; a deck with no slides gets it as
    its only one.
    """
    spans = slide_spans(text)
    if not spans:
        # Nothing but settings, or nothing at all: add it at the end, with a
        # blank line after whatever is there.
        end = len(text)
        lead = "" if not text.strip() else ("\n" if text.endswith("\n") else "\n\n")
        return SlideEdit(start=end, end=end, text=lead + slide,
                         cursor=end + len(lead), slide=0)
    after = max(-1, min(after, len(spans) - 1))
    if after < 0:
        start = spans[0][0]
        return SlideEdit(start=start, end=start, text=slide + DEFAULT_GAP,
                         cursor=start, slide=0)
    end = spans[after][1]
    return SlideEdit(start=end, end=end, text=DEFAULT_GAP + slide,
                     cursor=end + len(DEFAULT_GAP), slide=after + 1)


def toggle_skip(text: str, index: int) -> SlideEdit | None:
    """Put ``<!-- skip -->`` on slide *index*, or take it off."""
    slides = parse_deck(text).slides
    if not 0 <= index < len(slides):
        return None
    slide = slides[index]
    return _toggle_mark(slide, syntax.SKIP, slide.asks_skip)


def toggle_skip_section(text: str, index: int) -> SlideEdit | None:
    """
    Skip the section that slide *index* is in, or no longer.

    The mark goes on the section's first slide.  ``None`` before the first
    section.
    """
    deck = parse_deck(text)
    if not 0 <= index < len(deck):
        return None
    start = deck.section_starts[index]
    if start is None:
        return None
    slide = deck.slides[start]
    return _toggle_mark(slide, syntax.SKIP_SECTION, slide.asks_skip_section)


def _toggle_mark(slide: Slide, kind: str, there: bool) -> SlideEdit:
    if not there:
        return SlideEdit(start=slide.start, end=slide.start,
                         text=f"<!-- {kind} -->\n", cursor=slide.start,
                         slide=slide.index)
    # Only what is on the slide: in the script the mark is not one.
    start = slide.end - len(slide.source)
    return SlideEdit(start=start, end=start + len(slide.body),
                     text=skip.without(slide.body, kind).strip("\n"),
                     cursor=start, slide=slide.index)
