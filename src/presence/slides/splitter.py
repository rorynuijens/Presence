"""
splitter.py — Markdown-level operations on raw slide text.

All functions here work purely on strings; none produce HTML or CSS.
They form the pre-processing stage before anything is rendered.  Where a
slide, a column or the notes begin is the parser's answer (``syntax.py``);
this is where the text is cut at it.
"""

import re

from . import syntax


def _pieces(text: str, kind: str) -> list[str]:
    """*text* cut at every mark of *kind*; always at least one piece."""
    marks = syntax.read(text).lines_of(kind)
    if not marks:
        return [text]
    lines = text.split("\n")
    starts = [0, *(ln + 1 for ln in marks)]
    ends = [*marks, len(lines)]
    return ["\n".join(lines[a:b]) for a, b in zip(starts, ends)]


# Compiled once at module level so is_title_slide() does not recompile on
# every call.
_TITLE_DISQUALIFIERS = re.compile(
    r'^#{4,}'              # h4 or deeper
    r'|^[-*+]\s'           # unordered list
    r'|^\d+\.\s'           # ordered list
    r'|^[ \t]{0,3}```'    # fenced code block (backtick, up to 3 spaces indent)
    r'|^[ \t]{0,3}~~~'    # fenced code block (tilde, up to 3 spaces indent)
    r'|^\|'                # table row
    r'|^>'                 # blockquote
    r'|!\[',               # image
    re.MULTILINE,
)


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
        else: no lists, fenced code, tables, blockquotes, or images.
    """
    if slide_index != 0:
        return False

    lines = slide_md.strip().splitlines()

    atx_h1 = sum(1 for line in lines if re.match(r'^#\s', line))

    setext_h1 = sum(
        1 for i, line in enumerate(lines)
        if i > 0 and re.match(r'^=+\s*$', line) and lines[i - 1].strip()
    )

    if atx_h1 + setext_h1 != 1:
        return False

    return not _TITLE_DISQUALIFIERS.search(slide_md)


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
        if level <= 3 and words:
            return _strip_inline_markdown(words)
    lines = slide_md.strip().splitlines()
    for i, line in enumerate(lines):
        if i > 0 and re.match(r'^[=-]+\s*$', line) and lines[i - 1].strip():
            return _strip_inline_markdown(lines[i - 1].strip())
    return fallback


def _strip_inline_markdown(text: str) -> str:
    """Remove common inline Markdown markers and HTML comments from *text*."""
    text = re.sub(r'<!--.*?-->', '', text, flags=re.DOTALL)
    # Bold+italic combined (***…*** / ___…___) — must precede bold/italic
    text = re.sub(r'\*{3}([^*]+)\*{3}', r'\1', text)
    text = re.sub(r'_{3}([^_]+)_{3}', r'\1', text)
    # Bold/italic
    text = re.sub(r'\*{1,2}([^*]+)\*{1,2}', r'\1', text)
    text = re.sub(r'_{1,2}([^_]+)_{1,2}', r'\1', text)
    # Inline code
    text = re.sub(r'`([^`]+)`', r'\1', text)
    # Strikethrough
    text = re.sub(r'~~([^~]+)~~', r'\1', text)
    # Links: [text](url) and [text][ref] 
    text = re.sub(r'\[([^\]]+)\]\([^)]*\)', r'\1', text)
    text = re.sub(r'\[([^\]]+)\]\[[^\]]*\]', r'\1', text)
    # Custom id attributes {#id}
    text = re.sub(r'\{#[^}]+\}', '', text)
    return text.strip()
