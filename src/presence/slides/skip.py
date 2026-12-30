"""
skip.py — the slides a talk leaves out.

``<!-- skip -->`` on a line of its own skips the slide it is on, and
``<!-- skip: section -->`` on the first slide of a section skips all of it.
Which slides that comes to is the model's answer (``Deck.skipped``), because
it takes the whole deck to say where a section ends.

A skipped slide is still laid out: the strip and the presenter's grid show it.
What it is left out of, and why, is in docs/decisions/0036-skipping.md.

Pure strings, no GTK.
"""
from __future__ import annotations

from . import syntax


def _lines(text: str, *kinds: str) -> tuple[int, ...]:
    if "skip" not in text:              # nearly every slide
        return ()
    return tuple(line for kind, line in syntax.read(text).marks if kind in kinds)


def skips_slide(text: str) -> bool:
    """Whether *text*, one slide, asks to be skipped itself."""
    return bool(_lines(text, syntax.SKIP))


def skips_section(text: str) -> bool:
    """Whether *text*, one slide, asks for its whole section to be skipped."""
    return bool(_lines(text, syntax.SKIP_SECTION))


def blanked(text: str) -> str:
    """*text* with the marks taken out, and every line still where it was."""
    found = _lines(text, syntax.SKIP, syntax.SKIP_SECTION)
    if not found:
        return text
    lines = text.split("\n")
    for line in found:
        lines[line] = ""
    return "\n".join(lines)


def without(text: str, *kinds: str) -> str:
    """
    *text* without the lines that hold a mark of *kinds*, or of either kind.

    What is left is the slide as it was before it was skipped.
    """
    found = _lines(text, *(kinds or (syntax.SKIP, syntax.SKIP_SECTION)))
    if not found:
        return text
    return "\n".join(line for number, line in enumerate(text.split("\n"))
                     if number not in found)
