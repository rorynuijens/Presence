"""
syntax.py — Reading Presence's own marks out of Markdown.

``---``, ``|||``, ``^^^``, ``+++``, ``<!-- agenda -->`` and ``<!-- skip -->``
are lines of their own; pictures with their ``{…}`` block and ``<!-- key: value -->`` comments
sit among the words.  Each is a rule in a markdown-it parser, so what is code
and what is not is Markdown's own answer: a mark inside a code block, or a
picture between backticks, is what the writer wrote and nothing more.
``docs/SYNTAX.md`` is the description a writer reads.

The parser here only looks.  It never renders: it says where the marks are,
as lines and character offsets, and the text itself is cut by its callers,
who have to keep every line number true.

Reading a long deck this way takes many times longer than a keystroke may, so
the deck is read a slide at a time and each reading is remembered by its
text.  Typing in one slide reads that slide again and no other.

Pure strings, no GTK.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from markdown_it import MarkdownIt
from markdown_it.rules_block import StateBlock
from markdown_it.rules_inline import StateInline
from markdown_it.token import Token

__all__ = ["SLIDE", "COLUMN", "NOTES", "STEP", "AGENDA", "SKIP",
           "SKIP_SECTION", "Reading", "Picture",
           "read", "pictures", "directives", "cut", "dividers", "code_spans"]

# What a line of its own can be.
SLIDE  = "slide"
COLUMN = "column"
NOTES  = "notes"
STEP   = "step"
AGENDA = "agenda"
SKIP   = "skip"
SKIP_SECTION = "skip: section"

_MARKS = {"---": SLIDE, "|||": COLUMN, "^^^": NOTES, "+++": STEP}
_COMMENT_MARK_RE = re.compile(
    r"<!--[ \t]*(?:(?P<agenda>agenda)|skip(?P<section>[ \t]*:[ \t]*section)?)"
    r"[ \t]*-->")

# Where a deck might divide.  Only a hint of where to look: whether such a
# line does divide is the parser's answer.
_RULE_LINE_RE = re.compile(r"^[ \t]*---[ \t]*\r?$", re.MULTILINE)

# A picture, matched where the parser has reached a "!".  The source ends at
# whitespace or a closing paren, and the block stays on the tag's last line.
_PICTURE_RE = re.compile(
    r'!\[(?P<alt>[^\]]*)\]'
    r'\((?P<src>[^)\s"\']+)(?:\s+"[^"]*")?\)'
    r'(?:\{(?P<attrs>[^}\n]*)\})?'
)
_DIRECTIVE_RE = re.compile(
    r"<!--[ \t]*(?P<key>[\w-]+)[ \t]*:[ \t]*(?P<value>.+?)[ \t]*-->")


# ── What a reading says ──────────────────────────────────────────────────────

@dataclass(frozen=True)
class Reading:
    """The blocks of one piece of Markdown that Presence acts on."""

    #: ``(kind, line)`` for every mark on a line of its own, in order.
    marks: tuple[tuple[str, int], ...]
    #: ``(first, last)`` line of every code block, fences included.
    code: tuple[tuple[int, int], ...]
    #: The line each item of an outermost list starts on.
    items: tuple[int, ...]
    #: ``(level, text)`` of every ``#`` heading that is not in a list or quote.
    headings: tuple[tuple[int, str], ...]

    def lines_of(self, kind: str) -> tuple[int, ...]:
        """The lines holding a mark of *kind*."""
        return tuple(line for found, line in self.marks if found == kind)


@dataclass(frozen=True)
class Picture:
    """One picture tag, by where its parts are in the text it was read from."""

    start: int
    end:   int
    #: ``(start, end)`` of the description, the source and what is between
    #: the braces.  The last is None for a tag without a block.
    alt_span:   tuple[int, int]
    src_span:   tuple[int, int]
    attrs_span: tuple[int, int] | None

    def moved(self, by: int) -> Picture:
        """The same picture in a text where it sits *by* characters later."""
        def shift(span: tuple[int, int]) -> tuple[int, int]:
            return span[0] + by, span[1] + by
        return Picture(self.start + by, self.end + by, shift(self.alt_span),
                       shift(self.src_span),
                       shift(self.attrs_span) if self.attrs_span else None)

    @property
    def tag_end(self) -> int:
        """Where the tag itself ends, with any ``{…}`` block left off."""
        return self.attrs_span[0] - 1 if self.attrs_span else self.end


# ── The parser ───────────────────────────────────────────────────────────────

def _mark_rule(state: StateBlock, start: int, _end: int, silent: bool) -> bool:
    """A line that is one of Presence's marks and nothing else."""
    if state.is_code_block(start):
        return False
    pos = state.bMarks[start] + state.tShift[start]
    line = state.src[pos:state.eMarks[start]].rstrip()
    kind = _MARKS.get(line)
    if kind is None:
        m = _COMMENT_MARK_RE.fullmatch(line)
        if m is None:
            return False
        kind = AGENDA if m["agenda"] else SKIP_SECTION if m["section"] else SKIP
    # "> ---" and "- ---" are a quote and a list item that hold a rule.
    if state.src[state.src.rfind("\n", 0, pos) + 1:pos].strip():
        return False
    if silent:
        return True
    state.line = start + 1
    token = state.push("presence_mark", "", 0)
    token.info = kind
    token.map = [start, state.line]
    return True


def _picture_rule(state: StateInline, silent: bool) -> bool:
    return _tag_rule(state, silent, "!", _PICTURE_RE, "presence_picture")


def _directive_rule(state: StateInline, silent: bool) -> bool:
    return _tag_rule(state, silent, "<", _DIRECTIVE_RE, "presence_directive")


def _tag_rule(state: StateInline, silent: bool, opens: str,
              pattern: re.Pattern, name: str) -> bool:
    if state.src[state.pos] != opens:
        return False
    m = pattern.match(state.src, state.pos)
    if m is None:
        return False
    if not silent:
        state.push(name, "", 0).meta = {"match": m}
    state.pos = m.end()
    return True


def _presence_plugin(md: MarkdownIt) -> None:
    """Add Presence's marks to *md*, ahead of the rules they would lose to."""
    md.block.ruler.before(
        "code", "presence_mark", _mark_rule,
        {"alt": ["paragraph", "reference", "blockquote", "list"]})
    md.inline.ruler.before("escape", "presence_picture", _picture_rule)
    md.inline.ruler.before("escape", "presence_directive", _directive_rule)


# Only the blocks that decide what is code.  Tables and underlined headings
# are left out because they would claim a "---" for themselves; to this
# reading they are paragraphs, which changes nothing it reports.
_md = (MarkdownIt("zero", {"maxNesting": 100})
       .enable(["code", "fence", "blockquote", "hr", "list", "heading"])
       .enable(["escape", "backticks"])
       .use(_presence_plugin))


def _parser_text(text: str) -> str:
    """*text* with line ends the parser knows, and every offset unmoved."""
    return text.replace("\r\n", " \n") if "\r" in text else text


@lru_cache(maxsize=4096)
def _blocks(text: str) -> tuple[Token, ...]:
    # The block parser alone: the inline pass is only needed for a slide's
    # pictures, and md.parse() would also tidy the text and move its offsets.
    tokens: list[Token] = []
    _md.block.parse(_parser_text(text), _md, {}, tokens)
    return tuple(tokens)


@lru_cache(maxsize=4096)
def read(text: str) -> Reading:
    """What *text* holds, block by block."""
    marks, code, items, headings = [], [], [], []
    tokens = _blocks(text)
    for i, token in enumerate(tokens):
        first, after = token.map or (0, 0)
        if token.type == "presence_mark":
            marks.append((token.info, first))
        elif token.type in ("fence", "code_block"):
            code.append((first, after - 1))
        elif token.type == "list_item_open" and token.level == 1:
            items.append(first)
        elif token.type == "heading_open" and token.level == 0:
            headings.append((int(token.tag[1:]), tokens[i + 1].content))
    return Reading(tuple(marks), tuple(code), tuple(items), tuple(headings))


# ── Marks among the words ────────────────────────────────────────────────────

@lru_cache(maxsize=4096)
def _tags(text: str) -> tuple[tuple[str, re.Match, _Offsets], ...]:
    """Every picture and directive in *text*, outside code, in order."""
    if "![" not in text and "<!--" not in text:
        return ()
    found = []
    lines = _parser_text(text).split("\n")
    starts = [0]
    for line in lines:
        starts.append(starts[-1] + len(line) + 1)
    for token in _blocks(text):
        if token.type != "inline" or not ("![" in token.content
                                          or "<!--" in token.content):
            continue
        children: list[Token] = []
        _md.inline.parse(token.content, _md, {}, children)
        offsets = None
        for child in children:
            if "match" not in child.meta:
                continue
            if offsets is None:
                offsets = _Offsets(token, lines, starts)
            found.append((child.type, child.meta["match"], offsets))
    return tuple(found)


class _Offsets:
    """
    Where a place in a paragraph's words is in the text they came from.

    The parser hands a paragraph over with each line's indent, list bullet
    or quote mark taken off the front, so what is left is the end of the
    line, and places are counted from there.
    """

    def __init__(self, token: Token, lines: list[str], starts: list[int]) -> None:
        self._from: list[tuple[int, int]] = []
        at = 0
        first = token.map[0] if token.map else 0
        for ln, words in enumerate(token.content.split("\n"), first):
            whole = lines[ln]
            # A heading may lose closing #s off the end too.
            lead = (len(whole.rstrip()) - len(words.rstrip())
                    if whole.rstrip().endswith(words.rstrip())
                    else whole.find(words))
            self._from.append((at, starts[ln] + lead))
            at += len(words) + 1

    def __call__(self, pos: int) -> int:
        for at, source in reversed(self._from):
            if pos >= at:
                return source + pos - at
        return pos

    def span(self, m: re.Match, group: str | int = 0) -> tuple[int, int]:
        """The place in the text of what *group* matched."""
        return self(m.start(group)), self(m.end(group))


@lru_cache(maxsize=4096)
def pictures(text: str) -> tuple[Picture, ...]:
    """Every picture tag in *text* that is not inside code, in order."""
    out = []
    for name, m, at in _tags(text):
        if name == "presence_picture":
            start, end = at.span(m)
            out.append(Picture(
                start, end, at.span(m, "alt"), at.span(m, "src"),
                at.span(m, "attrs") if m.group("attrs") is not None else None))
    return tuple(out)


@lru_cache(maxsize=4096)
def directives(text: str) -> tuple[tuple[str, str, int, int], ...]:
    """
    ``(key, value, start, end)`` of every ``<!-- key: value -->`` in *text*
    that begins its line and is not inside code, in order.
    """
    out = []
    for name, m, at in _tags(text):
        if name == "presence_directive":
            start, end = at.span(m)
            if not text[text.rfind("\n", 0, start) + 1:start].strip():
                out.append((m.group("key").lower(), m.group("value"), start, end))
    return tuple(out)


def cut(text: str, spans: list[tuple[int, int]]) -> str:
    """
    *text* without *spans*, keeping any line break inside one, so every line
    after it is still the line it was.
    """
    out, last = [], 0
    for start, end in spans:
        out += [text[last:start], "\n" * text.count("\n", start, end)]
        last = end
    return "".join(out) + text[last:]


# ── The whole document ───────────────────────────────────────────────────────

def dividers(body: str) -> list[tuple[int, int]]:
    """
    ``(start, end)`` of every line that divides two slides in *body*, the
    text after the settings block; ``end`` is past the line break.

    The first line divides nothing, there being no slide above it.
    """
    rules = [(m.start(), min(m.end() + 1, len(body)))
             for m in _RULE_LINE_RE.finditer(body) if m.start() > 0]
    found: list[tuple[int, int]] = []
    start, i = 0, 0
    while i < len(rules):
        hit = _first_divider(body, start, rules, i)
        if hit is None:
            break
        found.append(rules[hit])
        start, i = rules[hit][1], hit + 1
    return found


def _first_divider(body: str, start: int, rules: list[tuple[int, int]],
                   i: int) -> int | None:
    """
    Which of *rules*, from the *i*-th on, ends the slide starting at *start*.

    Nearly always the next one.  When that one is code, more of the text is
    read, twice as far each time, so a code block left open at the top of a
    long deck costs two readings of the deck rather than one per rule.
    """
    reach = 1
    while True:
        last = min(i + reach, len(rules)) - 1
        piece = body[start:rules[last][1]]
        lines = read(piece).lines_of(SLIDE)
        if start == 0:
            lines = tuple(ln for ln in lines if ln > 0)
        if lines:
            return _rule_on_line(body, start, rules, i, lines[0])
        if last == len(rules) - 1:
            return None
        reach *= 2


def _rule_on_line(body: str, start: int, rules: list[tuple[int, int]],
                  i: int, line: int) -> int:
    """Which rule is *line* lines below *start*."""
    at, counted = 0, start
    while True:
        at += body.count("\n", counted, rules[i][0])
        if at >= line:
            return i
        counted = rules[i][0]
        i += 1


def code_spans(body: str) -> list[tuple[int, int]]:
    """``(start, end)`` of every code block in *body*, whole lines."""
    out = []
    start = 0
    for divider in dividers(body) + [(len(body), len(body))]:
        piece = body[start:divider[0]]
        if code := read(piece).code:
            starts = [start]
            for line in piece.split("\n"):
                starts.append(starts[-1] + len(line) + 1)
            out += [(starts[first], min(starts[last + 1], divider[0]))
                    for first, last in code]
        start = divider[1]
    return out
