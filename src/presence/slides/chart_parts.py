"""
chart_parts.py — What every kind of chart is written with.

The room it has, the table around it with its headings, how a number is
written, and what makes a piece stand out.  ``chart_html.py`` puts these
together into the charts themselves.
"""

from __future__ import annotations

import html
import math
from dataclasses import dataclass

from .chart import STACKED, Chart, Style

#: A chart's letters, as a share of the slide's height, and how wide one is.
FONT = 0.034
_LETTER = 0.56
#: The tallest and the shortest a chart gets, as shares of the slide's height.
_TALLEST, _SHORTEST = 0.62, 0.34


@dataclass(frozen=True)
class Taken:
    """What a block of words takes of the slide's height."""

    #: With one line, and the space around it.
    one:  float
    #: For every line after that.
    more: float


@dataclass(frozen=True)
class Words:
    """
    What the words of a theme take of the slide's height.

    As it is here it fits the built-in themes; ``chart_measure.py`` measures.
    """

    #: What there is to fill, inside the margins.
    room:     float = 0.79
    #: Headings of the first, second and third level.
    headings: tuple[Taken, ...] = (Taken(0.14, 0.09),) * 3
    text:     Taken = Taken(0.08, 0.07)
    item:     Taken = Taken(0.08, 0.07)
    #: What a list takes besides its items.
    lists:    float = 0.0


@dataclass(frozen=True)
class Room:
    """What there is to draw on: the width in pixels, and the slide's height."""

    width:  int = 1075
    slide:  int = 720
    #: The share of the slide's height the chart may take.
    share:  float = _TALLEST
    #: The colours of the series, for what is drawn as an SVG.
    colours: tuple[str, ...] = ()
    #: How tall the words are that share the slide with it.
    words:  Words = Words()

    @property
    def font(self) -> int:
        return int(self.slide * FONT)

    @property
    def height(self) -> int:
        return int(self.slide * max(_SHORTEST, min(_TALLEST, self.share)))


def drawing(kind: str, n: int, name: str, room: Room, box: str, inside: str,
            strong: bool = False) -> str:
    """
    A drawing in the colour of series *n*, read out as *name*.

    The stylesheet gives it that colour in a browser; WeasyPrint only knows
    the one written here.
    """
    colour = room.colours[n - 1] if n <= len(room.colours) else ""
    colour = f' color="{colour}"' if colour else ""
    return (f'<svg class="{kind}" data-series="{n}"{strong_attr(strong)}{colour}'
            f' aria-hidden="true" xmlns="http://www.w3.org/2000/svg" viewBox="{box}"'
            f' preserveAspectRatio="none">'
            f'<title>{html.escape(name)}</title>{inside}</svg>')


def measures(**places: float | str) -> str:
    """Measurements as custom properties: ``x=5`` is ``--p-chart-x:5%``."""
    said = ";".join(
        f"--p-chart-{name.replace('_', '-')}:"
        + (value if isinstance(value, str) else f"{round(value, 3):g}%")
        for name, value in places.items())
    return f' style="{said}"'


def strong_attr(strong: bool) -> str:
    """The attribute of a piece that stands out."""
    return ' data-strong=""' if strong else ""


def spelled(text: str, strong: bool = False) -> str:
    """*text* out of the table, as bold as it is there when it stands out."""
    text = html.escape(text)
    return f"<strong>{text}</strong>" if strong else text


def table_of(chart: Chart, room: Room, line: int | None, inside: str,
             shape: str = "", **places: float | str) -> str:
    """*inside* as the table that is the chart, *places* being measured on it."""
    stamp = f' data-src-line="{line}"' if line is not None else ""
    shape = f' data-shape="{shape}"' if shape else ""
    # The rest turns quiet when something stands out.
    shape += ' data-marked=""' if chart.strong else ""
    size = measures(height=f"{room.height}px", **places)
    return (f'<table class="chart" role="table" data-chart="{chart.kind}"'
            f'{shape}{stamp}{size}>{inside}</table>')


def heading(chart: Chart) -> str:
    """The names of the series: the key, when there is more than one."""
    names = "".join(
        f'<th role="columnheader" scope="col" class="chart-name"'
        f' data-series="{n}"{strong_attr(chart.all_strong(n - 1))}>'
        f'{spelled(s.name, chart.all_strong(n - 1))}</th>'
        for n, s in enumerate(chart.series, start=1))
    key = ' class="chart-key"' if len(chart.series) > 1 else ""
    return (f'<thead role="rowgroup"><tr role="row"{key}>'
            f'<th role="columnheader" scope="col" class="chart-corner">'
            f'{html.escape(chart.corner)}</th>{names}</tr></thead>')


def width_of(text: str, room: Room) -> float:
    """About how many pixels wide *text* is; wide letters count double."""
    return sum(2 if ord(c) > 0x2E7F else 1 for c in text) * room.font * _LETTER


def ticks_for(low: float, high: float) -> list[float]:
    """Three to six round numbers that hold *low* to *high* between them."""
    span = (high - low) or abs(high) or 1.0
    size = 10 ** math.floor(math.log10(span / 4))
    step = next(size * n for n in (1, 2, 2.5, 5, 10) if span / (size * n) <= 5)
    first, last = math.floor(low / step + 1e-9), math.ceil(high / step - 1e-9)
    return [round(n * step, 12) for n in range(first, max(last, first + 1) + 1)]


def on_axis(value: float, ticks: list[float], style: Style) -> str:
    """*value* on the axis, written as the table writes its numbers."""
    step = ticks[1] - ticks[0]
    places = max(0, min(10, -math.floor(math.log10(step) + 1e-9)))
    if round(step, places) != round(step, 10):      # 2.5, 0.25
        places += 1
    return number(value, places, style)


def number(value: float, places: int, style: Style) -> str:
    """*value* as the table would write it, with *places* decimals."""
    text = f"{abs(value):,.{places}f}".translate(
        str.maketrans({",": style.thousands, ".": style.decimal}))
    return f"{'−' if value < 0 else ''}{style.before}{text}{style.after}"


def total_texts(chart: Chart) -> list[str]:
    """
    What to write at the end of each stacked bar.

    Nothing when the numbers do not have one unit, because they cannot be
    added up, or when each bar is a whole of 100% and says so already.
    """
    totals, style = chart.totals(), chart.style
    if chart.kind != STACKED or not style.same or (
            style.after.strip() == "%" and all(abs(t - 100) < 1.5 for t in totals)):
        return [""] * len(totals)
    return [number(t, min(style.places, 10), style) for t in totals]
