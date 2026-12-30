"""
chart.py — A table that asks to be drawn as a chart.

``<!-- chart: bars -->`` above an ordinary Markdown table draws it as bars,
``lines`` or ``shares`` (a ring).  The first column names the points and every
other column is a series.  This module finds the tables that ask, reads their
numbers, and says why one of them cannot be drawn: it then stays a table, and
the reason goes to the problem list.  ``chart_html.py`` draws them.

Pure strings, no GTK.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from markdown_it import MarkdownIt
from markdown_it.token import Token

from . import syntax
from .message import Message

BARS, LINES, SHARES = "bars", "lines", "shares"
KINDS = (BARS, LINES, SHARES)

#: What one chart can hold and still be read from the back of a room.
MOST_POINTS = {BARS: 24, LINES: 60, SHARES: 6}
MOST_SERIES = {BARS: 4, LINES: 4, SHARES: 1}

_md = MarkdownIt("commonmark", {"html": False}).enable(["table"])


class CannotDraw(ValueError):
    """Why a table stays a table; its only argument is a :class:`Message`."""


@dataclass(frozen=True)
class Series:
    """One column of numbers."""

    name:   str
    #: The numbers as they were written, for the labels.
    texts:  tuple[str, ...]
    #: The numbers themselves; None for an empty cell.
    values: tuple[float | None, ...]


@dataclass(frozen=True)
class Style:
    """How the table's writer writes a number, for the ones on the axis."""

    before:  str = ""
    after:   str = ""
    decimal: str = "."


@dataclass(frozen=True)
class Chart:
    """A table that can be drawn."""

    kind:   str
    #: The heading above the points.
    corner: str
    points: tuple[str, ...]
    series: tuple[Series, ...]
    style:  Style = Style()


# ── Which tables ask ─────────────────────────────────────────────────────────

def without_marks(text: str) -> tuple[str, dict[int, str]]:
    """
    *text* without its ``<!-- chart: … -->`` comments, and what each of them
    asked for, by the line it was on.  No line moves.
    """
    found = [(value, start, end)
             for key, value, start, end in syntax.directives(text)
             if key == "chart"] if "chart" in text else []
    return (syntax.cut(text, [(start, end) for _value, start, end in found]),
            {text.count("\n", 0, start): value.strip().lower()
             for value, start, _end in found})


def tables_asked_for(text: str, asked: dict[int, str]) -> dict[int, str]:
    """
    The line each asked-for table should start on, and the kind of chart.

    That is the first line with anything on it below the comment.
    """
    lines = text.split("\n")
    out = {}
    for line, kind in asked.items():
        below = line if lines[line].strip() else line + 1
        while below < len(lines) and not lines[below].strip():
            below += 1
        out[below] = kind
    return out


@lru_cache(maxsize=1024)
def problems(markdown: str, lang: str = "") -> tuple[Message, ...]:
    """Why each chart *markdown* asks for that cannot be drawn is not."""
    text, asked = without_marks(markdown)
    if not asked:
        return ()
    wanted = tables_asked_for(text, asked)
    found = {tokens[0].map[0]: tokens for tokens in tables(_md.parse(text))
              if tokens[0].map}
    out = []
    for line, kind in wanted.items():
        try:
            if line not in found:
                raise CannotDraw(Message("there is no table right below it"))
            read(found[line], kind, lang)
        except CannotDraw as reason:
            out.append(reason.args[0])
    return tuple(out)


def tables(tokens: list[Token]) -> list[list[Token]]:
    """The tokens of each table that is not inside a list or a quote."""
    out, start = [], None
    for i, token in enumerate(tokens):
        if token.type == "table_open" and token.level == 0:
            start = i
        elif token.type == "table_close" and start is not None:
            out.append(tokens[start:i + 1])
            start = None
    return out


# ── Reading a table ──────────────────────────────────────────────────────────

def read(table: list[Token], kind: str, lang: str = "") -> Chart:
    """The chart in the tokens of *table*.  Raises :class:`CannotDraw`."""
    if kind not in KINDS:
        raise CannotDraw(Message(
            "“{name}” is not a kind of chart. Use bars, lines or shares",
            name=kind))
    rows = _cells(table)
    head, body = rows[0], rows[1:]
    if len(head) < 2 or not body:
        raise CannotDraw(Message(
            "the table needs a column of names, a column of numbers and at "
            "least one row"))
    if len(body) > MOST_POINTS[kind]:
        raise CannotDraw(Message(
            "it has {count} rows, and the most is {most}",
            count=len(body), most=MOST_POINTS[kind]))
    if kind == SHARES and len(head) > 2:
        raise CannotDraw(Message("shares need exactly one column of numbers"))
    if len(head) - 1 > MOST_SERIES[kind]:
        raise CannotDraw(Message(
            "it has {count} columns of numbers, and the most is {most}",
            count=len(head) - 1, most=MOST_SERIES[kind]))

    columns = [tuple(row[i] for row in body) for i in range(1, len(head))]
    written = [_Written(text) for column in columns for text in column if text]
    comma = _decimal_comma(written, lang)
    series = tuple(
        Series(name, column, tuple(_value(text, name, comma) for text in column))
        for name, column in zip(head[1:], columns))
    _check_sums(series, kind)
    return Chart(kind, head[0], tuple(row[0] for row in body), series,
                 _style(written, comma))


def _cells(table: list[Token]) -> list[list[str]]:
    """The words in every cell, row by row, without their markup."""
    rows: list[list[str]] = []
    for token in table:
        if token.type == "tr_open":
            rows.append([])
        elif token.type == "inline":
            rows[-1].append(" ".join("".join(
                child.content if child.type in ("text", "code_inline") else
                " " if child.type in ("softbreak", "hardbreak") else ""
                for child in token.children or ()).split()))
    return rows


def _check_sums(series: tuple[Series, ...], kind: str) -> None:
    values = [v for s in series for v in s.values if v is not None]
    if not values:
        raise CannotDraw(Message("there are no numbers in it"))
    if kind == SHARES:
        if min(values) < 0:
            raise CannotDraw(Message("a share cannot be less than zero"))
        if not sum(values):
            raise CannotDraw(Message("the shares add up to zero"))


# ── Numbers as people write them ─────────────────────────────────────────────

# A currency or a word before it, the digits, and a unit after it.
_NUMBER_RE = re.compile(
    r"(?P<before>[^\d.,+\-−–]*?)\s*(?P<sign>[+\-−–]?)\s*(?P<money>[^\w\s.,+\-]?)\s*"
    r"(?P<digits>\d[\d.,'’\s]*|[.,]\d+)(?P<after>.*)")

#: Languages that write 1.5 for one and a half; the others write 1,5.
_POINT_LANGUAGES = {"en", "zh", "ja", "ko", "th", "he", "hi", "ga", "cy", "mt"}


class _Written:
    """A cell taken apart: what is before the digits, the digits, the rest."""

    def __init__(self, text: str) -> None:
        self.text = text
        m = _NUMBER_RE.fullmatch(text)
        # A second number in it makes it a range, a date or a sentence.
        self.ok = m is not None and not re.search(r"\b\d|^[eE]\d", m["after"])
        self.negative = bool(m and m["sign"] in ("-", "−", "–") and m["sign"])
        self.before = (m["before"] + m["money"]).strip() if m else ""
        digits = m["digits"] if m else ""
        self.digits = re.sub(r"[\s'’]", "", digits)
        # A space between the digits and the unit belongs to the unit.
        spaces = digits[len(digits.rstrip()):]
        self.after = (spaces and " ") + m["after"].strip() if m else ""
        self.after = self.after.rstrip()


def _decimal_comma(written: list[_Written], lang: str) -> bool:
    """
    Whether a comma is the decimal sign in this table.

    One number that can only be read one way settles it for all of them.
    ``1.234`` and ``1,234`` can be read two ways; then the deck's language
    does.
    """
    for number in (w.digits for w in written):
        dots, commas = number.count("."), number.count(",")
        if dots and commas:
            return number.rfind(",") > number.rfind(".")
        for sign, count in ((".", dots), (",", commas)):
            if count > 1:                       # 1.234.567: it groups
                return sign == "."
            if count == 1 and not re.fullmatch(r"[1-9]\d{0,2}[.,]\d{3}", number):
                return sign == ","
    return bool(lang) and re.split(r"[-_]", lang.lower())[0] not in _POINT_LANGUAGES


def _value(text: str, column: str, comma: bool) -> float | None:
    if text in ("", "-", "–", "—"):
        return None
    number = _Written(text)
    digits = number.digits
    if comma:
        digits = digits.replace(".", "").replace(",", ".")
    else:
        digits = digits.replace(",", "")
    try:
        if not number.ok or len(digits) > 30:
            raise ValueError
        value = float(digits)
    except ValueError:
        raise CannotDraw(Message(
            "“{text}” in the column “{column}” is not a number",
            text=text if len(text) <= 40 else text[:39] + "…",
            column=column)) from None
    return -value if number.negative else value


def _style(written: list[_Written], comma: bool) -> Style:
    """The currency and unit, when every number has the same one."""
    numbers = [w for w in written if w.ok]
    before, after = {w.before for w in numbers}, {w.after for w in numbers}
    return Style(before.pop() if len(before) == 1 else "",
                 after.pop() if len(after) == 1 else "",
                 "," if comma else ".")
