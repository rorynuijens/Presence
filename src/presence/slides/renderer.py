"""
renderer.py — Markdown-to-HTML renderer and Pygments CSS helper.

Public API
----------
render_slide_content(markdown_text: str) -> str
    Convert Markdown to an HTML fragment with table support.

get_pygments_css(style_name: str) -> str
    Return the Pygments CSS for the named style.
    Called by css.py at import time — must never raise.
"""
from __future__ import annotations

import html as _html
import math
import re
from dataclasses import replace
from functools import lru_cache

from markdown_it import MarkdownIt
from markdown_it.token import Token

from . import chart, links
from .chart_html import Room, draw

# ── Pygments (optional) ───────────────────────────────────────────────────────

try:
    from pygments import highlight as _highlight
    from pygments.formatters import HtmlFormatter as _HtmlFormatter
    from pygments.lexers import find_lexer_class_by_name as _find_lexer
    from pygments.lexers import TextLexer as _TextLexer
    _PYGMENTS = True
except ImportError:
    _PYGMENTS = False


@lru_cache(maxsize=1)
def _style_names() -> frozenset:
    """
    Every Pygments style name.  Finding them asks every installed Python
    package whether it adds one, so it is done once per process.
    """
    from pygments.styles import get_all_styles
    return frozenset(get_all_styles())


@lru_cache(maxsize=32)
def get_pygments_css(style_name: str = "friendly",
                     selector: str = ".highlight") -> str:
    """
    Return the Pygments CSS for *style_name*, for code inside *selector*.

    Called by css.py to embed code-block highlighting in the slide CSS.
    Returns an empty string if Pygments is not installed.  The answer for
    a name never changes while the app runs, so it is kept.

    The name comes from a theme file, so it is only used if it is one of
    the installed styles; anything else gets "friendly".  That stops a
    theme from making Pygments go looking for a style somewhere else.
    """
    if not _PYGMENTS:
        return ""
    try:
        safe_style = style_name if style_name in _style_names() else "friendly"
        return _HtmlFormatter(style=safe_style).get_style_defs(selector)
    except Exception:
        try:
            return _HtmlFormatter(style="default").get_style_defs(selector)
        except Exception:
            return ""


# ── markdown-it renderer with tables and strikethrough ───────────────────────────────────

# Construct once at import time.
# "commonmark" preset with html=False (the default, but stated explicitly so
# a future markdown-it-py version change cannot silently enable raw HTML
# pass-through, which would allow <script> tags in user Markdown to reach
# the generated HTML and PDF).
# "table" adds GFM-style pipe tables, and "strikethrough" ~~crossed out~~.
_md = MarkdownIt("commonmark", {"html": False}).enable(["table", "strikethrough"])


def render_slide_content(markdown_text: str,
                         line_offset: int | None = None,
                         room: Room | None = None, lang: str = "") -> str:
    """
    Convert *markdown_text* to an HTML fragment (no <html>/<body> wrapper).

    Supports GFM-style pipe tables and all standard CommonMark Markdown.
    Fenced code blocks are syntax-highlighted by Pygments when available.
    GitHub-style callout blockquotes (> [!info], > [!tip], etc.) are
    transformed into <div class="callout-KIND"> elements.

    When *line_offset* is given, every top-level block carries a
    ``data-src-line`` attribute holding its line number in the source
    document (*line_offset* plus the block's line within this fragment).
    That is what lets a layout measurement of the rendered page be traced
    back to the line the writer needs to edit.

    A table under ``<!-- chart: … -->`` is drawn as a chart.  *room* is what
    there is to draw it in, and *lang* the deck's language, which can decide
    how a number is read.

    Returns an empty string for empty/whitespace-only input.
    Falls back to a <pre> block on any error so slides never go blank.
    """
    if not markdown_text or not markdown_text.strip():
        return ""
    try:
        html = _render(markdown_text, line_offset, room or Room(), lang)
        if _PYGMENTS:
            html = _highlight_code_blocks(html)
        html = _transform_callouts(html)
        return html
    except Exception:
        return f"<pre>{_html.escape(markdown_text)}</pre>"


def _render(markdown_text: str, line_offset: int | None, room: Room,
            lang: str) -> str:
    """
    Render, with charts drawn and each block stamped with its source line.

    Parsing and rendering are driven separately rather than through
    _md.render() so the tokens can be annotated in between; the shared parser
    is never mutated, which keeps this safe for concurrent callers.
    """
    text, asked = chart.without_marks(markdown_text)
    tokens = _md.parse(text)
    links.set_right(tokens)
    if asked:
        tokens = _with_charts(tokens, chart.tables_asked_for(text, asked),
                              line_offset, room, lang)
    for token in tokens if line_offset is not None else ():
        # Every block, not just top-level ones: a fourteen-item list is a
        # single top-level block, and "this list is too long" is far less
        # useful than pointing at the item where the room runs out.
        if token.block and token.map:
            token.attrSet("data-src-line", str(line_offset + token.map[0]))
    return _md.renderer.render(tokens, _md.options, {})


def _with_charts(tokens: list[Token], wanted: dict[int, str],
                 line_offset: int | None, room: Room, lang: str) -> list[Token]:
    """
    *tokens* with each table that starts on a line of *wanted* drawn as the
    chart it asks for.  One that cannot be drawn is left as it is.
    """
    drawn = {}
    for table in chart.tables(tokens):
        line = table[0].map[0] if table[0].map else -1
        if line in wanted:
            try:
                drawn[id(table[0])] = (
                    chart.read(table, wanted[line], lang), line, len(table))
            except chart.CannotDraw:
                pass                    # chart.problems() says why
    if not drawn:
        return tokens

    room = replace(room, share=_share_left(tokens, drawn, room))
    out, skip = [], 0
    for token in tokens:
        if skip:
            skip -= 1
        elif id(token) in drawn:
            found, line, length = drawn[id(token)]
            block = Token("html_block", "", 0)
            block.content = draw(
                found, room, None if line_offset is None else line_offset + line)
            out.append(block)
            skip = length - 1
        else:
            out.append(token)
    return out


def _share_left(tokens: list[Token], drawn: dict, room: Room) -> float:
    """
    The share of the slide's height each chart can have, next to the words.

    An estimate, from the lines those words will take: how tall they really
    are is only known once the slide is laid out, and a chart has to have a
    size before that.
    """
    left, inside, heading = 0.79, 0, False
    for token in tokens:
        if id(token) in drawn:
            inside = drawn[id(token)][2]
        if inside:
            inside -= 1
        elif token.type == "heading_open":
            heading = True
        elif token.type in ("tr_open", "hr"):
            left -= 0.055
        elif token.type in ("inline", "fence", "code_block") and token.level < 9:
            wide = room.width / (room.slide * (0.045 if heading else 0.026))
            lines = sum(max(1, math.ceil(len(line) / wide))
                        for line in token.content.splitlines() or [""])
            left -= lines * (0.09 if heading else 0.07) + (0.05 if heading else 0.01)
            heading = False
    return left / len(drawn)


_CALLOUT_KINDS = {
    "note": "info", "info": "info", "tip": "tip",
    "warning": "warning", "caution": "danger", "danger": "danger",
}

_CALLOUT_RE = re.compile(
    r"<blockquote([^>]*)>\s*<p[^>]*>\[!([a-zA-Z]+)\](.*?)</blockquote>",
    re.DOTALL,
)

# The one attribute that has to survive a block being rewritten: it is what
# ties a laid-out box back to the line the writer edits, and what a reveal
# step is measured against.
_SRC_LINE_RE = re.compile(r'\s*(data-src-line="\d+")')


def _carried(attrs: str) -> str:
    """The source-line stamp out of *attrs*, ready to append to a new tag."""
    m = _SRC_LINE_RE.search(attrs or "")
    return f" {m.group(1)}" if m else ""


def _transform_callouts(html: str) -> str:
    """
    Convert GitHub-style callout blockquotes to <div class="callout-KIND"> elements.

    Handles both same-paragraph (> [!info]\n> text) and split-paragraph forms.

    The blockquote and its first paragraph are matched with their attributes
    rather than bare, because every block carries a ``data-src-line`` stamp
    in a real build and the bare form silently matched nothing there — a
    callout reached the PDF as a blockquote reading "[!tip]".  The stamp is
    carried onto the div it becomes, so the fold and the reveal steps can
    still find the block.
    """
    def _replace(m: re.Match[str]) -> str:
        kind = _CALLOUT_KINDS.get(m.group(2).lower())
        if kind is None:
            return m.group(0)
        stamp = _carried(m.group(1))
        after = m.group(3)
        if after.startswith("</p>"):
            # Separate paragraphs: [!type]</p>\n<p>content</p>\n
            inner = after[4:].strip()
        else:
            # Same paragraph: [!type]\ncontent</p>\n (or " content</p>")
            end = after.find("</p>")
            text = after[:end].strip() if end != -1 else after.strip()
            rest = after[end + 4:].strip() if end != -1 else ""
            inner = f"<p>{text}</p>{rest}" if text else rest
        return f'<div class="callout-{kind}"{stamp}>{inner}</div>'

    return _CALLOUT_RE.sub(_replace, html)


# A fenced code block with a language, as markdown-it writes it.  The
# attributes either side of the class are kept: a real build stamps every
# block with data-src-line.
_CODE_BLOCK_RE = re.compile(
    r'<pre><code\b([^>]*?)\bclass="language-([^"]+)"([^>]*)>(.*?)</code></pre>',
    re.DOTALL,
)

# One formatter serves every block: it holds only its options.
if _PYGMENTS:
    _FORMATTER = _HtmlFormatter(nowrap=True, cssclass="highlight")


@lru_cache(maxsize=128)
def _lexer_class(lang: str):
    """
    The Pygments lexer for *lang*, or None when there is none.

    Looking a name up means searching every lexer Pygments knows, and for a
    name it does not know, asking every installed package for more.  A deck
    uses the same few languages over and over, so each answer is kept.
    """
    try:
        return _find_lexer(lang)
    except Exception:
        return None


def _highlight_code_blocks(html: str) -> str:
    """
    Colour the code in every fenced block that names its language.

    The block's data-src-line stamp moves out to the wrapper div, because
    that is the element a fold names and a reveal step hides, background
    and all.  A language Pygments does not know is shown as plain text.
    """
    def _replace(m: re.Match[str]) -> str:
        lang  = m.group(2)
        stamp = _carried(m.group(1) + m.group(3))
        # markdown-it HTML-escapes the code content; unescape before highlighting
        code = _html.unescape(m.group(4))
        found = _lexer_class(lang)
        lexer = found() if found is not None else _TextLexer()
        highlighted = _highlight(code, lexer, _FORMATTER)
        safe_lang = _html.escape(lang)
        return (
            f'<div class="highlight"{stamp}>'
            f'<pre><code class="language-{safe_lang}">'
            f"{highlighted}"
            f"</code></pre></div>"
        )

    return _CODE_BLOCK_RE.sub(_replace, html)
