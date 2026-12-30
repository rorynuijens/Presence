"""
deck.py — One reading of a document: its settings and its slides.

A deck is read here once, and everything else asks this reading rather than
splitting the text again for itself: the build, the thumbnail strip, the
editor's slide bands, the word count, the exports and the slide moves.  When
two of those split the document their own way they disagree about where a
slide is, and that is a bug the writer sees.

A :class:`Deck` is a snapshot of one text.  It never changes; a new text is
a new deck.

The cheap part is done up front: the settings block, and where each slide
starts and ends.  That is what the editor needs on every keystroke.  The
rest of a slide — its script, pictures, steps and title — is worked out the
first time something asks for it, and then remembered.

Pure Python, no GTK: the command-line tool and the tests use it too.
"""

from __future__ import annotations

import bisect
from dataclasses import dataclass, field
from functools import cached_property, lru_cache

from ..slides import reveal as _reveal
from ..slides import skip, syntax
from ..slides.agenda import agenda_lines
from ..slides.frontmatter import (SettingsProblem, extract_slide_directives,
                                  frontmatter_span, parse_frontmatter,
                                  settings_problem, strip_slide_directives)
from ..slides.image_attrs import extract_images_with_attrs
from ..slides.rehearsal import slide_key
from ..slides.script import Timing, slide_timing
from ..slides.splitter import (extract_speaker_notes, infer_slide_title,
                               is_title_slide, plain_words)


# What a slide says depends on nothing but its own text, and the editor reads
# the whole deck on every keystroke while only one slide changes.  So these
# readings are remembered by text: the slides that did not change cost a
# lookup, not a re-read.

@lru_cache(maxsize=4096)
def _notes_split(source: str) -> tuple[str, str]:
    return extract_speaker_notes(source)


@lru_cache(maxsize=4096)
def _title_of(body: str, index: int) -> str:
    return infer_slide_title(body, fallback=f"Slide {index + 1}")


def _section_of(body: str) -> str | None:
    """
    The section a slide opens: the text of its first heading when that is a
    single ``#``, or None.  Headings inside code do not count, and neither
    does a slide whose first heading is ``##`` or deeper.
    """
    for level, words in syntax.read(body).headings:
        return (plain_words(words, body) or None) if level == 1 else None
    return None


def _step_lines_in(body: str) -> tuple[int, ...]:
    """The lines of *body* holding a ``+++`` outside code."""
    if _reveal.STEP_MARKER not in body:
        return ()
    return syntax.read(body).lines_of(syntax.STEP)


@dataclass(frozen=True)
class Image:
    """One picture on a slide, as its tag and attribute block describe it."""

    #: Where the picture is, as written.
    src: str
    #: What it shows, in words.  This becomes the PDF's alt text.
    alt: str
    #: Only what the writer set in the ``{…}`` block.
    attrs: dict
    #: The automatic look with ``attrs`` laid over it.
    layout: dict

    def as_dict(self) -> dict:
        """A fresh, changeable copy, in the shape the renderer works with."""
        return {"src": self.src, "alt": self.alt,
                "attrs": dict(self.attrs), "layout": dict(self.layout)}


@dataclass(frozen=True, eq=False)
class Slide:
    """
    One slide: where it sits in the document, and what it says.

    ``source`` is the slide's own text with the blank lines around it left
    off.  In the document the slide runs from character ``start``, the
    beginning of its first line, to ``end``; an indent on that first line
    is the one thing between them that ``source`` leaves out.  Its first
    line is ``start_line``, which is None for a slide that was handed over
    already split, with no document to count lines in.
    """

    index: int
    source: str
    start: int
    end: int
    start_line: int | None
    #: The line of the ``---`` above this slide, or of the settings block's
    #: closing ``---`` for the first slide.  -1 when there is neither.
    opening_line: int = -1
    #: The deck's settings, which decide whether lists step.
    meta: dict = field(default_factory=dict, repr=False)

    # ── The parts of a slide ─────────────────────────────────────────────────

    @property
    def _split(self) -> tuple[str, str]:
        return _notes_split(self.source)

    @property
    def body(self) -> str:
        """What is on the slide: everything above the ``^^^``."""
        return self._split[0]

    @property
    def notes(self) -> str:
        """The script: everything below the ``^^^``."""
        return self._split[1]

    @property
    def has_notes(self) -> bool:
        return bool(self.notes.strip())

    @cached_property
    def directives(self) -> dict:
        """The slide's ``<!-- key: value -->`` settings."""
        return extract_slide_directives(self.body)

    @cached_property
    def _extracted(self) -> tuple[str, tuple[Image, ...]]:
        text, found = extract_images_with_attrs(self.body)
        images = tuple(Image(src=d.get("src", ""), alt=d.get("alt", ""),
                             attrs=d.get("attrs", {}), layout=d.get("layout", {}))
                       for d in found)
        return text, images

    @property
    def images(self) -> tuple[Image, ...]:
        return self._extracted[1]

    @cached_property
    def _planned(self) -> tuple[str, tuple[int, ...]]:
        text, steps = _reveal.plan(
            skip.blanked(strip_slide_directives(self._extracted[0])),
            self.directives, self.meta)
        return text, tuple(steps)

    @property
    def cleaned(self) -> str:
        """
        The words to render: no pictures, no directives, and every ``+++``
        blanked so no line moves.
        """
        return self._planned[0]

    @property
    def steps(self) -> tuple[int, ...]:
        """The line in :attr:`cleaned` where each step after the first begins."""
        return self._planned[1]

    @property
    def step_count(self) -> int:
        return len(self.steps) + 1

    @property
    def title(self) -> str:
        """The slide's heading, or "Slide N" when it has none."""
        return self.title_at(self.index)

    def title_at(self, position: int) -> str:
        """The same, for a slide that is counted as the *position*-th."""
        return _title_of(self.body, position)

    @cached_property
    def is_title(self) -> bool:
        """Whether this is the cover slide."""
        return is_title_slide(self.body, self.index)

    @property
    def section(self) -> str | None:
        """The section this slide opens (a single-``#`` first heading), or None."""
        return _section_of(self.body)

    @property
    def has_agenda(self) -> bool:
        """Whether the slide asks for an agenda with ``<!-- agenda -->``."""
        return bool(agenda_lines(self.body))

    @property
    def starts_section(self) -> bool:
        """
        Whether a section starts here.  The cover does not start one, nor does
        a slide that holds an agenda ("# Agenda" is not a section).
        """
        return bool(self.section) and not self.is_title and not self.has_agenda

    @property
    def asks_skip(self) -> bool:
        """Whether ``<!-- skip -->`` is on this slide."""
        return skip.skips_slide(self.body)

    @property
    def asks_skip_section(self) -> bool:
        """Whether ``<!-- skip: section -->`` is on this slide."""
        return skip.skips_section(self.body)

    @property
    def step_marker_lines(self) -> tuple[int, ...]:
        """The document lines holding a ``+++`` that this slide acts on."""
        if self.start_line is None:
            return ()
        # The slide's text starts on its first line, so a line within it is
        # that many lines below.  An indent stripped off the front moves no
        # line.
        return tuple(self.start_line + ln for ln in _step_lines_in(self.body))

    @property
    def pictures(self) -> tuple[syntax.Picture, ...]:
        """
        Every picture tag on the slide and in its script, by where it is in
        the document.
        """
        # An indent stripped off the front is the only difference between the
        # slide's text and the document's.
        by = self.end - len(self.source)
        return tuple(p.moved(by) for p in syntax.pictures(self.source))

    # ── Identity and timing ──────────────────────────────────────────────────

    @property
    def key(self) -> str:
        """
        Same words, same slide: what the strip matches pictures by.

        Skipping a slide does not make it another one.
        """
        return f"{skip.without(self.body).strip()}\x00{self.notes}"

    @cached_property
    def rehearsal_key(self) -> str:
        """What a rehearsed time is filed under (see rehearsal.slide_key)."""
        return slide_key(skip.without(self.body), self.notes)

    def timing(self, wpm: int = 110) -> Timing:
        """How long this slide takes to say, at *wpm* words a minute."""
        return slide_timing(self.notes, self.cleaned, wpm)


@dataclass(frozen=True, eq=False)
class Deck:
    """
    A document, read: its settings and its slides, in order.

    ``separator_lines`` are the lines the editor marks as dividers: every
    ``---`` that splits slides, and the two that fence the settings block.
    ``settings_lines`` are those two, ``(opening, closing)``, or None when
    the document has no settings block.  ``settings_problem`` says why a block
    that was meant as settings is not one, and is a slide instead.
    """

    text: str
    meta: dict
    slides: tuple[Slide, ...]
    separator_lines: frozenset[int] = frozenset()
    settings_lines: tuple[int, int] | None = None
    settings_problem: SettingsProblem | None = None

    # ── Questions about the whole deck ───────────────────────────────────────

    def __len__(self) -> int:
        return len(self.slides)

    @property
    def offsets(self) -> list[int]:
        """The character each slide starts at."""
        return [s.start for s in self.slides]

    @property
    def spans(self) -> list[tuple[int, int]]:
        """``(start, end)`` of each slide's own text."""
        return [(s.start, s.end) for s in self.slides]

    def slide_at(self, offset: int) -> int:
        """
        The slide holding character *offset*.

        The blank lines and the ``---`` after a slide belong to it, and
        anything above the first slide belongs to the first.
        """
        if not self.slides:
            return 0
        return max(0, bisect.bisect_right(self.offsets, offset) - 1)

    @cached_property
    def first_is_title(self) -> bool:
        """Whether the deck opens with a cover, which is not numbered."""
        return bool(self.slides) and self.slides[0].is_title

    def pictures_between(self, start: int, end: int) -> list[syntax.Picture]:
        """The picture tags that lie wholly within *start*..*end*."""
        if not self.slides:
            return []
        return [p for s in self.slides[self.slide_at(start):self.slide_at(end) + 1]
                for p in s.pictures if start <= p.start and p.end <= end]

    @cached_property
    def side_ordinals(self) -> tuple[int, ...]:
        """
        For each slide, how many slides of the talk before it hold one picture
        beside words.  Which side a lone picture takes alternates down the deck, so
        a slide has to know this to be laid out the same way alone as in
        the whole deck.
        """
        out, count = [], 0
        for s in self.slides:
            out.append(count)
            if (len(s.images) == 1 and s.cleaned.strip()
                    and s.index not in self.skipped):
                count += 1
        return tuple(out)

    @cached_property
    def step_marker_lines(self) -> frozenset[int]:
        """Every document line holding a ``+++`` that a slide acts on."""
        return frozenset(ln for s in self.slides for ln in s.step_marker_lines)

    # ── Sections, and what is skipped ────────────────────────────────────────

    @cached_property
    def section_starts(self) -> tuple[int | None, ...]:
        """For each slide, the slide its section starts at, or None."""
        out: list[int | None] = []
        start = None
        for s in self.slides:
            if s.starts_section:
                start = s.index
            out.append(start)
        return tuple(out)

    @cached_property
    def skipped(self) -> frozenset[int]:
        """The slides that are not in the talk (slides/skip.py)."""
        whole = {s.index for s in self.slides
                 if s.asks_skip_section and s.starts_section}
        return frozenset(
            s.index for s, start in zip(self.slides, self.section_starts)
            if s.asks_skip or start in whole)

    @cached_property
    def talk(self) -> tuple[Slide, ...]:
        """The slides the room is taken through, in order."""
        return tuple(s for s in self.slides if s.index not in self.skipped)

    @cached_property
    def running_order(self) -> tuple[Slide, ...]:
        """The talk, and after it the skipped slides: the order of the pages."""
        return self.talk + tuple(self.slides[i] for i in sorted(self.skipped))

    @cached_property
    def talk_positions(self) -> tuple[int, ...]:
        """For each slide, how many slides of the talk come before it."""
        gone = sorted(self.skipped)
        return tuple(i - bisect.bisect_left(gone, i)
                     for i in range(len(self.slides)))

    @cached_property
    def sections(self) -> tuple[str, ...]:
        """The titles an agenda lists: where a section of the talk starts."""
        return tuple(s.section for s in self.talk
                     if s.starts_section and s.section)

    @property
    def has_steps(self) -> bool:
        """Whether any slide of the talk reveals in steps."""
        return any(s.steps for s in self.talk)

    def timing(self, wpm: int = 110) -> Timing:
        """How long the whole talk takes, summed slide by slide."""
        per = [s.timing(wpm) for s in self.talk]
        return Timing(sum(t.seconds for t in per), sum(t.words for t in per),
                      any(t.from_script for t in per))

    def rehearsal_slides(self) -> list[tuple[str, str]]:
        """``(key, title)`` for every slide, as a rehearsal files them."""
        return [(s.rehearsal_key, s.title) for s in self.slides]


def parse_deck(text: str) -> Deck:
    """
    Read *text* into a :class:`Deck`.

    A slide's text is found where it actually is: the settings block is cut
    off the front, the rest is split on ``---`` lines outside code,
    and each piece keeps its own position.  Nothing is found by searching
    for it afterwards, which would land on the first place the same words
    appear — the settings block, if a slide repeats its title.
    """
    meta, body = parse_frontmatter(text)
    # The body is always the end of the text, whatever the settings block
    # looked like, so this is where it starts.
    body_start = len(text) - len(body)

    separators: set[int] = set()
    fence_close = -1
    settings = None
    span = frontmatter_span(text) if body_start else None
    if span is not None:
        settings = (text.count("\n", 0, span[0]), text.count("\n", 0, span[1]))
        separators.update(settings)
        fence_close = settings[1]

    slides: list[Slide] = []
    # Lines are counted as the scan moves forward, never from the top again.
    line, counted_to = 0, 0

    def line_of(offset: int) -> int:
        nonlocal line, counted_to
        line += text.count("\n", counted_to, offset)
        counted_to = offset
        return line

    opening = fence_close
    part_start = 0
    for divider in [*syntax.dividers(body), None]:
        part_end = divider[0] if divider is not None else len(body)
        part = body[part_start:part_end]
        source = part.strip()
        if source:
            # From the start of the slide's first line, so an indent the
            # slide opens with belongs to the slide and moves with it.
            lead = part[:len(part) - len(part.lstrip())]
            start = body_start + part_start + lead.rfind("\n") + 1
            end = body_start + part_start + len(part.rstrip())
            slides.append(Slide(index=len(slides), source=source, start=start,
                                end=end, start_line=line_of(start),
                                opening_line=opening, meta=meta))
        if divider is not None:
            opening = line_of(body_start + divider[0])
            separators.add(opening)
            part_start = divider[1]

    return Deck(text=text, meta=meta, slides=tuple(slides),
                separator_lines=frozenset(separators), settings_lines=settings,
                settings_problem=None if body_start else settings_problem(text))
