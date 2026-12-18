"""
spellscope.py — which parts of a deck are not prose.

A spell checker told to read a whole Markdown file underlines the YAML keys,
every identifier in a code block and the file name inside every picture tag.
This module says where those are, as ``(start, end)`` character offsets, so
the editor can mark them as text to leave alone.

Offsets are Python string indices, which are Unicode code points — the unit
GTK counts in — so they can be handed to a text buffer as they are.

Pure strings, no GTK.
"""

from __future__ import annotations

import re

from .frontmatter import frontmatter_span, parse_frontmatter

#: Used when the deck names no language.  Presence's own interface is English,
#: and so is the HTML it writes when ``lang`` is absent.
DEFAULT_LANGUAGE = "en"

_FENCE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})")
_INLINE_CODE_RE = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)")
# A picture tag in full: description, source and attribute block together.
# The description is words, but alt text is written to be read by a screen
# reader and would be spell-checked there; underlining it in the editor too
# would be right, if the source after it were not caught up in the same tag.
# So only the source and the attribute block are left alone.
_IMAGE_TARGET_RE = re.compile(r"!\[[^\]\n]*\](\([^)\s]*[^)]*\)(?:\{[^}\n]*\})?)")
_LINK_TARGET_RE = re.compile(r"\]\(([^)\s]+)")
_AUTOLINK_RE = re.compile(r"<(?:https?://|mailto:)[^>\s]+>|\bhttps?://[^\s)>]+")
_DIRECTIVE_RE = re.compile(r"<!--.*?-->", re.S)


def _merge(ranges: "list[tuple[int, int]]") -> "list[tuple[int, int]]":
    out: "list[tuple[int, int]]" = []
    for start, end in sorted(r for r in ranges if r[1] > r[0]):
        if out and start <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], end))
        else:
            out.append((start, end))
    return out


def unchecked_ranges(text: str) -> "list[tuple[int, int]]":
    """
    The stretches of *text* a spell checker should skip, sorted and
    non-overlapping: the frontmatter block, fenced code, inline code, the
    source and attributes of a picture, link addresses, bare URLs and HTML
    comments (which is where ``<!-- reveal: lists -->`` lives).
    """
    found: "list[tuple[int, int]]" = []

    span = frontmatter_span(text)
    body_from = 0
    if span is not None:
        found.append((0, span[1]))
        body_from = span[1]

    # Fences first, line by line, so nothing inside one is read as markup.
    # An unclosed fence runs to the end, as it does in the renderer.
    fence: "str | None" = None
    fence_start = 0
    prose: "list[tuple[int, int]]" = []     # what is left to scan for inline markup
    prose_start = body_from
    offset = body_from
    for line in text[body_from:].splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        match = _FENCE_RE.match(stripped)
        if fence is None:
            if match:
                fence = match.group(1)
                fence_start = offset
                prose.append((prose_start, offset))
        elif match and match.group(1)[0] == fence[0] \
                and len(match.group(1)) >= len(fence) \
                and not stripped.strip().strip(fence[0]):
            found.append((fence_start, offset + len(line)))
            fence = None
            prose_start = offset + len(line)
        offset += len(line)
    if fence is not None:
        found.append((fence_start, len(text)))
    else:
        prose.append((prose_start, len(text)))

    for lo, hi in prose:
        chunk = text[lo:hi]
        # Inline code before anything else: a backticked "![x](y)" is code.
        code = [(lo + m.start(), lo + m.end()) for m in _INLINE_CODE_RE.finditer(chunk)]
        found.extend(code)

        def free(a: int, b: int) -> bool:
            return not any(a < ce and cs < b for cs, ce in code)

        for m in _IMAGE_TARGET_RE.finditer(chunk):
            a, b = lo + m.start(1), lo + m.end(1)
            if free(a, b):
                found.append((a, b))
        for m in _LINK_TARGET_RE.finditer(chunk):
            a, b = lo + m.start(1), lo + m.end(1)
            if free(a, b):
                found.append((a, b))
        for pattern in (_AUTOLINK_RE, _DIRECTIVE_RE):
            for m in pattern.finditer(chunk):
                a, b = lo + m.start(), lo + m.end()
                if free(a, b):
                    found.append((a, b))

    return _merge(found)


def language_of(text: str) -> str:
    """
    The deck's language from its frontmatter ``lang``, as a locale code
    libspelling can look up (``tr``, ``en_GB``): a hyphenated tag is turned
    into an underscored one, and anything that is not a string falls back to
    :data:`DEFAULT_LANGUAGE`.
    """
    meta, _body = parse_frontmatter(text)
    value = meta.get("lang") if isinstance(meta, dict) else None
    if not isinstance(value, str):
        return DEFAULT_LANGUAGE
    value = value.strip().replace("-", "_")
    if not re.fullmatch(r"[A-Za-z]{2,3}(_[A-Za-z0-9]{2,8})*", value):
        return DEFAULT_LANGUAGE
    return value
