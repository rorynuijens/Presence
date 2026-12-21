"""
agenda.py — the slide that lists the deck's sections.

``<!-- agenda -->`` on a line of its own fills that place on the slide with
the deck's section titles, read afresh on every build.  A section is a slide
whose first heading is a single ``#``; the cover and the agenda slide itself
are not sections (the model's ``Deck.sections`` decides, from this module's
``agenda_lines()``).

The marker is swapped for a placeholder word before the slide is rendered,
on the same line, so every line number after it is still the line a fold
names; the placeholder's paragraph is then replaced with the list.  Raw HTML
is off in the renderer, so a marker nothing replaced would reach the slide
as its own literal text.

Pure strings, no GTK.
"""
from __future__ import annotations

import html as _html
import re

from . import reveal as _reveal

AGENDA_RE = re.compile(r"^[ \t]*<!--[ \t]*agenda[ \t]*-->[ \t]*$")

# Letters only, so Markdown leaves it exactly as it is.
_TOKEN = "PresenceAgendaPlaceholder"
_TOKEN_P_RE = re.compile(rf'<p((?: data-src-line="\d+")?)>{_TOKEN}</p>')


def agenda_lines(text: str) -> "tuple[int, ...]":
    """The lines of *text* holding ``<!-- agenda -->`` outside code."""
    if "agenda" not in text:
        return ()
    lines = text.splitlines()
    return tuple(ln for ln in _reveal.open_lines(text)
                 if ln < len(lines) and AGENDA_RE.match(lines[ln]))


def mark(slide_md: str) -> str:
    """*slide_md* with each agenda marker replaced by the placeholder word."""
    found = agenda_lines(slide_md)
    if not found:
        return slide_md
    lines = slide_md.split("\n")
    for ln in found:
        indent = lines[ln][:len(lines[ln]) - len(lines[ln].lstrip())]
        lines[ln] = indent + _TOKEN
    return "\n".join(lines)


def fill(html_frag: str, sections: "tuple[str, ...]") -> str:
    """
    *html_frag* with each placeholder replaced by the list of *sections*,
    or by nothing when there are none.  The list keeps the placeholder
    paragraph's source line, so a fold can still name it.
    """
    if _TOKEN not in html_frag:
        return html_frag
    items = "".join(f"<li>{_html.escape(title)}</li>" for title in sections)

    def as_list(line_attr: str) -> str:
        return f'<ol class="agenda"{line_attr}>{items}</ol>' if items else ""

    html_frag = _TOKEN_P_RE.sub(lambda m: as_list(m.group(1)), html_frag)
    # A marker written straight under other words shares their paragraph;
    # the list closes it, as an HTML parser closes a <p> at an <ol>.
    return html_frag.replace(_TOKEN, as_list(""))
