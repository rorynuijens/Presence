"""
splitter.py — Markdown-level operations on raw slide text.

All functions here work purely on strings; none produce HTML or CSS.
They form the pre-processing stage before anything is rendered.  Where a
slide, a column or the notes begin is the parser's answer (``syntax.py``);
this is where the text is cut at it.
"""

import re
from collections.abc import Iterator

from markdown_it import MarkdownIt
from markdown_it.token import Token

from . import syntax
from .frontmatter import strip_slide_directives
from .skip import blanked


def _pieces(text: str, kind: str) -> list[str]:
    """*text* cut at every mark of *kind*; always at least one piece."""
    marks = syntax.read(text).lines_of(kind)
    if not marks:
        return [text]
    lines = text.split("\n")
    starts = [0, *(ln + 1 for ln in marks)]
    ends = [*marks, len(lines)]
    return ["\n".join(lines[a:b]) for a, b in zip(starts, ends)]


#: Reads what the renderer reads, so that a slide is judged and named by what
#: is on it.
_md = MarkdownIt("commonmark", {"html": False}).enable(["table", "strikethrough"])

#: What a cover cannot hold.
_NOT_ON_A_COVER = {"bullet_list_open", "ordered_list_open", "fence",
                   "code_block", "table_open", "blockquote_open"}


def split_slides(markdown_text: str) -> list[str]:
    """
    Split a Markdown document into individual slide strings on ``---``
    lines.  Leading/trailing whitespace is stripped from each slide, and a
    slide with nothing in it is left out.  A ``---`` in code divides nothing.
    """
    starts, ends = [0], []
    for start, end in syntax.dividers(markdown_text):
        ends.append(start)
        starts.append(end)
    ends.append(len(markdown_text))
    parts = [markdown_text[a:b].strip() for a, b in zip(starts, ends)]
    return [p for p in parts if p]


def split_two_columns(slide_md: str) -> list[str] | None:
    """
    If *slide_md* contains one ``|||`` on its own line (outside code),
    return a two-element list [left, right].  Otherwise return None.
    """
    parts = _pieces(slide_md, syntax.COLUMN)
    if len(parts) == 2:
        return [parts[0].strip(), parts[1].strip()]
    return None


def right_column_start(slide_md: str) -> int | None:
    """
    The character in *slide_md* where the right column's text begins, or
    None when the slide is not split in two (see split_two_columns).

    Read off the ``|||`` line itself, so a right column that repeats words
    from the left one is still found where it is.
    """
    parts = _pieces(slide_md, syntax.COLUMN)
    if len(parts) != 2:
        return None
    return len(slide_md) - len(parts[1].lstrip())


def is_title_slide(slide_md: str, slide_index: int) -> bool:
    """
    Return True when this slide should receive the full-bleed hero layout.

    Rules:
      - Must be the first slide (index 0).
      - Must contain exactly one h1 (ATX ``# …`` or setext ``===`` style).
      - May contain a subtitle (h2, h3, or a plain paragraph) but nothing
        else: no lists, fenced code, tables, blockquotes, columns, or images.
    """
    if (slide_index != 0 or syntax.pictures(slide_md)
            or split_two_columns(slide_md)):
        return False
    tokens = _md.parse(blanked(strip_slide_directives(slide_md)))
    headings = [token.tag for token in tokens if token.type == "heading_open"]
    return (headings.count("h1") == 1 and set(headings) <= {"h1", "h2", "h3"}
            and not any(token.type in _NOT_ON_A_COVER for token in tokens))


def extract_speaker_notes(slide_md: str) -> tuple[str, str]:
    """
    Split a slide on ``^^^`` (on its own line, outside code).

    Returns (slide_content, notes).
    """
    parts = _pieces(slide_md, syntax.NOTES)
    if len(parts) >= 2:
        return parts[0].strip(), '\n'.join(parts[1:]).strip()
    return slide_md, ""


def infer_slide_title(slide_md: str, fallback: str) -> str:
    """
    Extract a plain-text title from the first heading in *slide_md*,
    stripping inline Markdown markers so the result is display-safe.  A
    ``# comment`` in a code block is not a heading.
    """
    for level, words in syntax.read(slide_md).headings:
        if level <= 3 and (said := plain_words(words, slide_md)):
            return said
    lines = slide_md.strip().splitlines()
    for i, line in enumerate(lines):
        if i > 0 and re.match(r'^[=-]+\s*$', line) and lines[i - 1].strip():
            return plain_words(lines[i - 1].strip(), slide_md)
    return fallback


def plain_words(text: str, slide_md: str = "") -> str:
    """
    The words of the heading *text* as the slide shows them, without marks.

    The renderer's own parser reads it, so what is a mark there is one here:
    the underscores of ``my_file_name`` are part of the name.  A picture and
    a comment are not words.  *slide_md* is where a ``[link][ref]`` finds its
    address.
    """
    text = syntax.cut(text, [(p.start, p.end) for p in syntax.pictures(text)])
    text = re.sub(r'<!--.*?-->|\{#[^}]+\}', '', text, flags=re.DOTALL)
    env: dict = {}
    if "][" in text or "[" in text and "]:" in slide_md:
        _md.parse(slide_md, env)
    return "".join(_words(_md.parseInline(text, env))).strip()


def _words(tokens: list[Token]) -> Iterator[str]:
    for token in tokens:
        if token.type in ("text", "code_inline"):
            yield token.content
        elif token.type in ("softbreak", "hardbreak"):
            yield " "
        elif token.children:
            yield from _words(token.children)
