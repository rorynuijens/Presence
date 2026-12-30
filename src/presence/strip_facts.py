"""
strip_facts.py — What the strip shows, worked out without a widget.

``slide_facts()`` reads each row's words off the document, and
``carry_over()`` decides which picture belongs to which slide after an edit.
"""

from __future__ import annotations

import difflib
from dataclasses import dataclass

from .model import Deck
from .slides.script import Timing


@dataclass(frozen=True)
class SlideFacts:
    """What a slide's own source says about it, with no build involved."""

    key:       str          # content identity, for matching rows across edits
    title:     str
    timing:    Timing
    has_notes: bool
    steps:     int = 1      # stops the slide takes, counting its reveals
    rkey:      str = ""     # what a rehearsal files this slide's time under
    section:   int | None = None    # the slide its section starts at
    skipped:   bool = False         # not in the talk
    asks_skip: bool = False         # by a mark of its own
    section_skipped: bool = False   # with its whole section


@dataclass(frozen=True)
class RowState:
    """What a row on screen is showing, as far as matching is concerned."""

    key:       str
    thumbnail: object = None
    stale:     bool = False
    overflow:  bool = False
    folded:    bool = False         # the section that starts here is folded


def carry_over(previous: list[RowState], new_keys: list) -> list[RowState]:
    """
    Match the rows already on screen to the slides now in the document.

    Position is not identity.  Pairing the two lists off by index means that
    inserting a slide at the top slides every picture below it onto the wrong
    row — correct title, someone else's picture — and leaves it there until
    the next build.  A sequence match over slide content anchors the slides
    that did not change, so only the run that really differs loses its place.

    A slide that was edited keeps its old picture, marked out of date: it is
    still that slide, and blanking it would strobe the strip on every pause
    in typing.  A slide that was inserted has no picture to keep.
    """
    new_keys = list(new_keys)
    carried  = [RowState(key=k, stale=True) for k in new_keys]
    filled: set = set()
    spent:  set = set()

    matcher = difflib.SequenceMatcher(
        a=[r.key for r in previous], b=new_keys, autojunk=False
    )
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            span = i2 - i1
        elif tag == "replace":
            span = min(i2 - i1, j2 - j1)
        else:                                   # insert / delete
            continue
        for off in range(span):
            src = previous[i1 + off]
            carried[j1 + off] = RowState(
                key=new_keys[j1 + off],
                thumbnail=src.thumbnail,
                # An unchanged slide keeps whatever it was; a changed one is
                # out of date by definition, however fresh its picture was.
                stale=src.stale if tag == "equal" else True,
                overflow=src.overflow,
                folded=src.folded,
            )
            filled.add(j1 + off)
            spent.add(i1 + off)

    # A slide moved by editing the text rather than by dragging its row reads
    # as a deletion and an insertion, and would arrive at its new position
    # with no picture.  Whatever the sequence match did not place is offered
    # once more by key alone: same content, same slide, same picture.
    loose: dict = {}
    for i, row in enumerate(previous):
        if i not in spent:
            loose.setdefault(row.key, []).append(row)
    for j, key in enumerate(new_keys):
        if j in filled or not loose.get(key):
            continue
        src = loose[key].pop(0)
        carried[j] = RowState(key=key, thumbnail=src.thumbnail,
                              stale=src.stale, overflow=src.overflow,
                              folded=src.folded)

    return carried


def slide_facts(deck: Deck, wpm: int = 110) -> list[SlideFacts]:
    """
    Everything the strip can know from the document alone.

    Both update paths go through here, so a row's number, title, script
    indicator and timing cannot say one thing while a build is fresh and
    something else a keystroke later.  Only the picture and the overflow
    badge are left needing a build, because only they are measured from one.

    The words timed are the deck's own reading of each slide, so they are
    the words the presenter view and the handout time too.
    """
    whole = {s.index for s in deck.slides
             if s.starts_section and s.asks_skip_section}
    return [SlideFacts(key=s.key, title=s.title, timing=s.timing(wpm),
                       has_notes=s.has_notes, steps=s.step_count,
                       rkey=s.rehearsal_key, section=start,
                       skipped=s.index in deck.skipped, asks_skip=s.asks_skip,
                       section_skipped=start in whole)
            for s, start in zip(deck.slides, deck.section_starts)]
