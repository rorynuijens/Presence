"""
formatting.py — What the formatting commands write.

Pure strings; ``actions.py`` puts them in the buffer.
"""

from __future__ import annotations

import re
from typing import NamedTuple

from ..slides.reveal import STEP_MARKER

TWO_COLUMNS   = "\n\n|||\n\n"
REVEAL_STEP   = f"\n\n{STEP_MARKER}\n\n"
SPEAKER_NOTES = "\n\n^^^\n\nSpeaker notes here"
COMMENT       = "<!-- note:  -->"


class Marked(NamedTuple):
    """Replace ``start`` up to ``end`` with ``text``, and select its words."""

    start: int
    end:   int
    text:  str
    #: Where the words are in the document afterwards, without their marks.
    words: tuple[int, int]


def toggle(text: str, start: int, end: int, mark: str) -> Marked:
    """
    Put *mark* round the words from *start* to *end*, or take it off them.

    The marks may be inside the selection or just outside it.  A selection
    that holds marked pieces among other words becomes one marked piece, so
    the next press has one pair to take away.
    """
    sign = mark[0]
    # The marks go against the words: "**word **" is not bold in Markdown.
    while start < end and text[start].isspace():
        start += 1
    while start < end and text[end - 1].isspace():
        end -= 1
    first, last = start, end
    while last - first > 2 and text[first] == text[last - 1] == sign:
        first, last = first + 1, last - 1
    while start > 0 and text[start - 1:start] == text[end:end + 1] == sign:
        start, end = start - 1, end + 1

    words, count = text[first:last], first - start
    bare = _without(words, mark)
    if _taken(mark, count) and bare == words:
        count -= _taken(mark, count)
    else:
        words = bare
        count += 0 if _taken(mark, count) else len(mark)
    around = sign * count
    return Marked(start, end, around + words + around,
                  (start + count, start + count + len(words)))


def _taken(mark: str, count: int) -> int:
    """
    How many of *count* signs in a row are *mark*: 0 when it is not there.

    One star is italic, two are bold and three are both.  Code can be fenced
    by any number of backticks, and all of them go together.
    """
    if mark == "*":
        return count % 2
    if mark == "`":
        return count
    return len(mark) if count >= len(mark) else 0


def _without(words: str, mark: str) -> str:
    """*words* without the pairs of *mark* in it."""
    sign = re.escape(mark[0])
    # Against a word on one side at least, or it is a bullet or a sum.
    runs = re.compile(rf"(?<![\s\\{sign}]){sign}+|(?<![\\{sign}]){sign}+(?![\s{sign}])")
    marks = [m for m in runs.finditer(words) if _taken(mark, len(m[0]))]
    if len(marks) % 2:                      # one stands alone, so it is a sign
        return words
    for m in reversed(marks):
        words = words[:m.start()] + words[m.start() + _taken(mark, len(m[0])):]
    return words


def closes_here(text: str, at: int, mark: str) -> bool:
    """Whether *at* is just before the *mark* that ends the piece it is in."""
    line = text[text.rfind("\n", 0, at) + 1:at]
    return text.startswith(mark, at) and line.count(mark) % 2 == 1


def heading(line: str, level: int) -> str:
    """*line* as a heading of *level*, whatever heading it was before."""
    return "#" * level + " " + line.lstrip("#").lstrip(" ")


def table(cols: int, rows: int) -> str:
    """An empty Markdown table; the header counts as one of the *rows*."""
    header = "| " + " | ".join(f"Col {c + 1}" for c in range(cols)) + " |"
    rule   = "|" + "|".join(["-------"] * cols) + "|"
    body   = ("| " + " | ".join([" " * 5] * cols) + " |\n") * (rows - 1)
    return f"\n{header}\n{rule}\n{body}"
