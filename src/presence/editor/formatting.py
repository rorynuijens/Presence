"""
formatting.py — What the formatting commands write.

Pure strings; ``actions.py`` puts them in the buffer.
"""

from __future__ import annotations

from ..slides.reveal import STEP_MARKER

NEW_SLIDE     = "\n\n---\n\n"
TWO_COLUMNS   = "\n\n|||\n\n"
REVEAL_STEP   = f"\n\n{STEP_MARKER}\n\n"
SPEAKER_NOTES = "\n\n^^^\n\nSpeaker notes here"
COMMENT       = "<!-- note:  -->"


def heading(line: str, level: int) -> str:
    """*line* as a heading of *level*, whatever heading it was before."""
    return "#" * level + " " + line.lstrip("#").lstrip(" ")


def table(cols: int, rows: int) -> str:
    """An empty Markdown table; the header counts as one of the *rows*."""
    header = "| " + " | ".join(f"Col {c + 1}" for c in range(cols)) + " |"
    rule   = "|" + "|".join(["-------"] * cols) + "|"
    body   = ("| " + " | ".join([" " * 5] * cols) + " |\n") * (rows - 1)
    return f"\n{header}\n{rule}\n{body}"
