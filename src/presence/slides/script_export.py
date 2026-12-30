"""
script_export.py — The talk's script on its own, as a text file.

The speaker notes under each slide's ``^^^`` are the words a speaker means
to say.  People paste them into a teleprompter app, an email to a
co-presenter, or a document to rehearse from, and none of those want the
slides.  This writes the notes out under each slide's title, in one of two
shapes:

* Markdown, for anything that reads Markdown.  The notes go in as the
  writer wrote them.
* Plain text, for anything that does not.  The notes are read the way the
  presenter's script pane reads them (``script.parse_script``), so the
  marks come off, a list item keeps its bullet or its number, and a link
  or picture becomes its words.

Every slide of the talk is listed, including those with no notes, so someone
reading along always knows which slide the room is looking at.  The labels are
the handout's: "Slide 3 · Results".  HTML comments are left out of both: they
hold slide settings, which nobody says out loud.

Pure strings, no GTK.
"""
from __future__ import annotations

import re
from typing import TYPE_CHECKING

from .script import BULLET, parse_script

if TYPE_CHECKING:
    from ..model import Deck

__all__ = ["MARKDOWN", "PLAIN", "script_of", "slide_label"]

MARKDOWN = "markdown"
PLAIN = "plain"

_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)


def slide_label(index: int, title: str) -> str:
    """'Slide 3 · Results', or just 'Slide 3' when that is all the title is."""
    label = f"Slide {index + 1}"
    title = (title or "").strip()
    return f"{label} · {title}" if title and title != label else label


def script_of(deck: Deck, form: str = MARKDOWN,
              fallback_title: str = "Script") -> str:
    """
    The whole script of *deck* as one text, in *form* (MARKDOWN or PLAIN).

    It opens with the deck's title from the frontmatter, or
    *fallback_title* (the caller passes the document's name).
    """
    title = str(deck.meta.get("title") or "").strip() or fallback_title
    markdown = form != PLAIN
    parts = [f"# {title}" if markdown else title]
    for position, slide in enumerate(deck.talk):
        label = slide_label(position, slide.title_at(position))
        parts.append(f"## {label}" if markdown else label)
        notes = _COMMENT_RE.sub("", slide.notes).strip()
        if notes:
            parts.append(notes if markdown else plain_text(notes))
    return "\n\n".join(p for p in parts if p) + "\n"


def plain_text(notes_md: str) -> str:
    """
    One slide's notes without their Markdown marks.

    Blocks are separated by a blank line, except that the items of one list
    stay on consecutive lines, indented two spaces a level.
    """
    out: list[str] = []
    previous = None
    for block in parse_script(notes_md):
        if block.kind == BULLET:
            line = "  " * block.level + block.text
            if previous == BULLET:
                out[-1] += "\n" + line
            else:
                out.append(line)
        else:
            out.append(block.text)
        previous = block.kind
    return "\n\n".join(out)
