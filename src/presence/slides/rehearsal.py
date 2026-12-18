"""
rehearsal.py — how long each slide really took, the last time through.

The strip and the presenter time a slide from its words: the script under
``^^^`` at the speaking rate, or the slide's own text where there is no
script.  That is a guess, and a rehearsal replaces it with a measurement.
This module is what a rehearsal keeps and how it is found again.

**A time belongs to a slide, not to a position.**  A slide moved, or a slide
inserted before it, must keep its time.  So each one is keyed on its own text
— the slide and its script, whitespace collapsed — and looked up by that key.
An edit changes the key, so a second chance matches on the title when the
title names exactly one slide both then and now: fixing a typo in a bullet
should not cost the measurement of a slide that was rehearsed an hour ago.
Anything else is not a slide that was rehearsed, and gets no time.

Pure strings and JSON; no GTK.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

# Shorter than this on a slide is passing through it, not presenting it:
# the speaker skipping ahead to find their place, or stepping back to check.
MIN_SECONDS = 2.0

_SPACE = re.compile(r"\s+")


@dataclass(frozen=True)
class SlideTime:
    key:     str
    title:   str
    seconds: float


@dataclass
class Rehearsal:
    """Every slide's measured time, and when it was last measured."""

    slides:   list[SlideTime] = field(default_factory=list)
    recorded: str = ""

    # ── Matching ──────────────────────────────────────────────────────────────

    def times_for(self, slides: "list[tuple[str, str]]") -> "list[float | None]":
        """
        The measured time of each of *slides*, given as ``(key, title)``.

        By key first; then by title, only where that title names one slide
        among those stored and one among those asked about.
        """
        by_key = {s.key: s.seconds for s in self.slides}
        stored_titles = Counter(s.title for s in self.slides)
        asked_titles = Counter(title for _key, title in slides)
        by_title = {s.title: s.seconds for s in self.slides
                    if stored_titles[s.title] == 1}
        out: list[float | None] = []
        for key, title in slides:
            if key in by_key:
                out.append(by_key[key])
            elif asked_titles[title] == 1 and title in by_title:
                out.append(by_title[title])
            else:
                out.append(None)
        return out

    # ── Recording ─────────────────────────────────────────────────────────────

    def merged(self, slides: "list[tuple[str, str]]",
               measured: "list[float | None]") -> "Rehearsal":
        """
        A new rehearsal: these slides, timed now where they were presented.

        A slide that was skipped this time keeps the time it had; a slide no
        longer in the deck is dropped.  So a rehearsal of the second half
        does not throw away the first.
        """
        before = self.times_for(slides)
        kept = []
        for (key, title), now, then in zip(slides, measured, before):
            seconds = now if now is not None else then
            if seconds is not None:
                kept.append(SlideTime(key, title, round(float(seconds), 1)))
        return Rehearsal(kept, datetime.now(timezone.utc).isoformat(timespec="seconds"))

    # ── On disk ───────────────────────────────────────────────────────────────

    def to_json(self) -> str:
        return json.dumps({"version": 1, "recorded": self.recorded,
                           "slides": [asdict(s) for s in self.slides]}, indent=1)

    @classmethod
    def from_json(cls, text: str) -> "Rehearsal":
        """Read one back; a file that does not parse is an empty rehearsal."""
        try:
            data = json.loads(text)
            slides = [SlideTime(str(s["key"]), str(s["title"]), float(s["seconds"]))
                      for s in data.get("slides", [])]
            return cls(slides, str(data.get("recorded", "")))
        except (ValueError, TypeError, KeyError, AttributeError):
            return cls()

    @classmethod
    def read(cls, path: Path) -> "Rehearsal | None":
        try:
            return cls.from_json(path.read_text(encoding="utf-8"))
        except OSError:
            return None

    def write(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(self.to_json(), encoding="utf-8")
        tmp.replace(path)


# ── Naming a slide ────────────────────────────────────────────────────────────

def slide_key(slide_body: str, notes: str) -> str:
    """The identity a slide's time is filed under: its words, not its place."""
    text = "\x00".join(_SPACE.sub(" ", part).strip() for part in (slide_body, notes))
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def deck_slides(markdown_text: str) -> "list[tuple[str, str]]":
    """``(key, title)`` for every slide of a document, in order."""
    from .frontmatter import parse_frontmatter
    from .splitter import extract_speaker_notes, infer_slide_title, split_slides

    _meta, body = parse_frontmatter(markdown_text)
    out = []
    for i, slide_md in enumerate(split_slides(body)):
        slide_body, notes = extract_speaker_notes(slide_md)
        out.append((slide_key(slide_body, notes),
                    infer_slide_title(slide_body, fallback=f"Slide {i + 1}")))
    return out


def format_seconds(seconds: float) -> str:
    """``0:52``, ``12:05`` — how the presenter and the strip quote a time."""
    m, s = divmod(int(round(seconds)), 60)
    return f"{m}:{s:02d}"
