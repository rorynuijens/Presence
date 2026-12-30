"""
chart_html.py — Drawing a table as a chart.

The chart *is* the table: the same rows, headings and cells, each put in its
place on the drawing by the stylesheet (``css_chart.py``).  So a screen reader
gets a table, in the PDF and in the exported page, and nothing is written
twice.  Only what a box cannot be, a line or a piece of a ring, is an SVG.

What is measured here goes out as custom properties, and what it looks like
is the stylesheet's: a theme may change all of it (decision 0035).
"""

from __future__ import annotations

import html
import math
from dataclasses import dataclass

from .chart import BARS, LINES, Chart, Series, Style

#: A chart's letters, as a share of the slide's height, and how wide one is.
FONT = 0.034
_LETTER = 0.56
#: The tallest and the shortest a chart gets, as shares of the slide's height.
_TALLEST, _SHORTEST = 0.62, 0.34
#: More bars than this do not each get a row of their own.
_MOST_ROWS = 16


@dataclass(frozen=True)
class Room:
    """What there is to draw on: the width in pixels, and the slide's height."""

    width:  int = 1075
    slide:  int = 720
    #: The share of the slide's height the chart may take.
    share:  float = _TALLEST
    #: The colours of the series, for what is drawn as an SVG.
    colours: tuple[str, ...] = ()

    @property
    def font(self) -> int:
        return int(self.slide * FONT)

    @property
    def height(self) -> int:
        return int(self.slide * max(_SHORTEST, min(_TALLEST, self.share)))


def _svg(kind: str, n: int, name: str, room: Room, box: str, inside: str) -> str:
    """
    A drawing in the colour of series *n*, read out as *name*.

    The stylesheet gives it that colour in a browser; WeasyPrint only knows
    the one written here.
    """
    colour = room.colours[n - 1] if n <= len(room.colours) else ""
    colour = f' color="{colour}"' if colour else ""
    return (f'<svg class="{kind}" data-series="{n}"{colour}'
            f' aria-hidden="true" xmlns="http://www.w3.org/2000/svg" viewBox="{box}"'
            f' preserveAspectRatio="none">'
            f'<title>{html.escape(name)}</title>{inside}</svg>')


def draw(chart: Chart, room: Room, line: int | None = None) -> str:
    """*chart* as HTML, with the line of the document it came from."""
    if chart.kind == BARS:
        return _bars(chart, room, line)
    if chart.kind == LINES:
        return _Plot(chart, room).lines(line)
    return _shares(chart, room, line)


# ── The pieces every chart has ───────────────────────────────────────────────

def _style(**measures: float | str) -> str:
    """Measurements as custom properties: ``x=5`` is ``--p-chart-x:5%``."""
    said = ";".join(
        f"--p-chart-{name.replace('_', '-')}:"
        + (value if isinstance(value, str) else f"{round(value, 3):g}%")
        for name, value in measures.items())
    return f' style="{said}"'


def _table(chart: Chart, room: Room, line: int | None, inside: str,
           shape: str = "", **measures: float | str) -> str:
    stamp = f' data-src-line="{line}"' if line is not None else ""
    shape = f' data-shape="{shape}"' if shape else ""
    size = _style(height=f"{room.height}px", **measures)
    return (f'<table class="chart" role="table" data-chart="{chart.kind}"'
            f'{shape}{stamp}{size}>{inside}</table>')


def _head(chart: Chart) -> str:
    """The names of the series: the key, when there is more than one."""
    names = "".join(
        f'<th role="columnheader" scope="col" class="chart-name"'
        f' data-series="{n}">{html.escape(s.name)}</th>'
        for n, s in enumerate(chart.series, start=1))
    key = ' class="chart-key"' if len(chart.series) > 1 else ""
    return (f'<thead role="rowgroup"><tr role="row"{key}>'
            f'<th role="columnheader" scope="col" class="chart-corner">'
            f'{html.escape(chart.corner)}</th>{names}</tr></thead>')


def _width_of(text: str, room: Room) -> float:
    """About how many pixels wide *text* is; wide letters count double."""
    return sum(2 if ord(c) > 0x2E7F else 1 for c in text) * room.font * _LETTER


def _ticks(low: float, high: float) -> list[float]:
    """Three to six round numbers that hold *low* to *high* between them."""
    span = (high - low) or abs(high) or 1.0
    size = 10 ** math.floor(math.log10(span / 4))
    step = next(size * n for n in (1, 2, 2.5, 5, 10) if span / (size * n) <= 5)
    first, last = math.floor(low / step + 1e-9), math.ceil(high / step - 1e-9)
    return [round(n * step, 12) for n in range(first, max(last, first + 1) + 1)]


def _said(value: float, ticks: list[float], style: Style) -> str:
    """*value* on the axis, written as the table writes its numbers."""
    step = ticks[1] - ticks[0]
    places = max(0, min(10, -math.floor(math.log10(step) + 1e-9)))
    if round(step, places) != round(step, 10):      # 2.5, 0.25
        places += 1
    text = f"{abs(value):,.{places}f}"
    if style.decimal == ",":
        text = text.translate(str.maketrans(",.", ".,"))
    return f"{'−' if value < 0 else ''}{style.before}{text}{style.after}"


# ── Bars and lines: a plot with points along it ──────────────────────────────

class _Plot:
    """Where everything goes on a plot with its points from left to right."""

    def __init__(self, chart: Chart, room: Room, axis: bool = True) -> None:
        self.chart, self.room = chart, room
        f = room.font
        values = [v for s in chart.series for v in s.values if v is not None]
        low, high = min(values), max(values)
        # A bar has to start at zero to be true; a line may start higher, and
        # its axis says so.
        if chart.kind == BARS or low < 0 < high or high - low >= abs(high) * 0.4:
            low, high = min(low, 0.0), max(high, 0.0)
        self.axis = axis
        self.ticks = _ticks(low, high) if axis else []
        if axis:
            low, high = self.ticks[0], self.ticks[-1]
        self.low, self.high = low, high
        self.top = round(f * 2.2)
        self.bottom = round(f * (3.4 if chart.corner else 1.9))
        self.height = room.height - self.top - self.bottom
        # Room for the values above the tallest bar, and below the lowest.
        spare = 0 if axis else 1.5 * f
        self.above = spare if high > 0 else 0.0
        self.below = spare if low < 0 else 0.0
        self.left = max((_width_of(_said(t, self.ticks, chart.style), room)
                         for t in self.ticks), default=-f * 0.6) + f * 0.6
        self.wide = room.width - self.left
        self.slot = self.wide / len(chart.points)

    def y(self, value: float) -> float:
        """How far up the plot *value* is, in percent."""
        span = (self.high - self.low) or 1.0
        inner = self.height - self.above - self.below
        return (self.below + (value - self.low) / span * inner) / self.height * 100

    def x(self, point: float) -> float:
        """The middle of the *point*-th slot, in percent."""
        return (self.left + (point + 0.5) * self.slot) / self.room.width * 100

    def fits(self) -> bool:
        """Whether every point's name and every value fits beside the next."""
        names = max(_width_of(p, self.room) for p in self.chart.points)
        values = max(_width_of(t, self.room)
                     for s in self.chart.series for t in s.texts)
        bars = len(self.chart.series)
        return (names <= self.slot * 0.96
                and values <= min(self.slot * 0.84 / bars, self.bar * 1.7))

    @property
    def bar(self) -> float:
        """How wide a bar is, in pixels."""
        return min(self.slot * 0.76 / len(self.chart.series),
                   self.room.slide * 0.1)

    @property
    def every(self) -> int:
        """Of how many points one is named, so that no two names touch."""
        widest = max(_width_of(p, self.room) for p in self.chart.points)
        return max(1, math.ceil((widest + self.room.font * 0.5) / self.slot))

    def scale(self) -> str:
        """The lines across with their numbers, and the line at zero."""
        lines = "".join(
            f'<span class="chart-rule"{_style(y=self.y(tick))}>'
            f'<span class="chart-tick">'
            f'{html.escape(_said(tick, self.ticks, self.chart.style))}'
            f'</span></span>' for tick in self.ticks)
        base = min(max(0.0, self.low), self.high)
        return f'{lines}<span class="chart-base"{_style(y=self.y(base))}></span>'

    def frame(self, line: int | None, drawn: str, rows: str, shape: str) -> str:
        return _table(
            self.chart, self.room, line,
            f'<caption class="chart-plot">{self.scale()}{drawn}</caption>'
            f'{_head(self.chart)}<tbody role="rowgroup">{rows}</tbody>', shape,
            top=f"{self.top}px", bottom=f"{self.bottom}px",
            left=self.left / self.room.width * 100)

    def rows(self, cell) -> str:
        """One row per point, its cells made by *cell*(series, n, point)."""
        out, every = [], self.every
        for i, name in enumerate(self.chart.points):
            quiet = " chart-quiet" if i % every else ""
            wide = self.slot * every / self.room.width * 100
            cells = "".join(cell(s, n, i) for n, s in
                            enumerate(self.chart.series, start=1))
            out.append(
                f'<tr role="row"><th role="rowheader" scope="row"'
                f' class="chart-point{quiet}"'
                f'{_style(x=self.x(i) - wide / 2, width=wide)}>'
                f'{html.escape(name)}</th>{cells}</tr>')
        return "".join(out)

    # ── Bars, standing up ────────────────────────────────────────────────────

    def bars(self, line: int | None) -> str:
        bar = self.bar / self.room.width * 100
        count = len(self.chart.series)

        def cell(series: Series, n: int, i: int) -> str:
            value = series.values[i]
            left = self.x(i) + (n - 1 - count / 2) * bar
            return _bar_cell(series, n, i, self.y(min(0.0, value or 0.0)),
                             self.y(max(0.0, value or 0.0)), not self.axis,
                             x=left, width=bar)
        return self.frame(line, "", self.rows(cell), "up")

    # ── Lines ────────────────────────────────────────────────────────────────

    def lines(self, line: int | None) -> str:
        last = {id(s): max((i for i, v in enumerate(s.values) if v is not None),
                           default=-1) for s in self.chart.series}
        one = len(self.chart.series) == 1
        written = one and self.fits_above()

        def cell(series: Series, n: int, i: int) -> str:
            value = series.values[i]
            if value is None:
                return _empty(n)
            quiet = "" if written or (one and i == last[id(series)]) else " chart-quiet"
            dot = ('<span class="chart-dot"></span>'
                   if len(series.values) <= 24 or i == last[id(series)] else "")
            # In a dip the line comes from above, so the number goes below.
            beside = [v for v in series.values[max(0, i - 1):i + 2]
                      if v is not None]
            dip = value == min(beside) < max(beside) and 0 < i < len(
                series.values) - 1
            side = ' data-below=""' if dip and self.y(value) > 12 else ""
            return (f'<td role="cell" class="chart-at" data-series="{n}"{side}'
                    f'{_style(x=self.x(i), down=f"{1 - self.y(value) / 100:.4f}")}>{dot}'
                    f'<span class="chart-value{quiet}">'
                    f'{html.escape(series.texts[i])}</span></td>')
        drawn = "".join(self._line(s, n)
                        for n, s in enumerate(self.chart.series, start=1))
        return self.frame(line, drawn, self.rows(cell), "")

    def fits_above(self) -> bool:
        widest = max(_width_of(t, self.room)
                     for s in self.chart.series for t in s.texts)
        return widest <= self.slot * 0.9

    def _line(self, series: Series, n: int) -> str:
        """The line through a series, broken where a number is missing."""
        width, height = self.room.width, self.height
        runs: list[list[str]] = [[]]
        for i, value in enumerate(series.values):
            if value is None:
                runs.append([])
            else:
                runs[-1].append(f"{self.x(i) / 100 * width:.1f},"
                                f"{(1 - self.y(value) / 100) * height:.1f}")
        thick = max(2, round(self.room.slide * 0.0055))
        lines = "".join(
            f'<polyline points="{" ".join(run)}" fill="none"'
            f' stroke="currentColor" stroke-width="{thick}"'
            f' stroke-linejoin="round" stroke-linecap="round"/>'
            for run in runs if len(run) > 1)
        return _svg("chart-line", n, series.name, self.room,
                    f"0 0 {width} {height}", lines)


def _empty(n: int) -> str:
    return f'<td role="cell" class="chart-none" data-series="{n}"></td>'


def _bar_cell(series: Series, n: int, i: int, start: float, end: float,
              written: bool, **place: float) -> str:
    """One bar from *start* to *end* percent of the plot, and its number."""
    value = series.values[i]
    if value is None:
        return _empty(n)
    below = value < 0
    side = ' data-below=""' if below else ""
    quiet = "" if written else " chart-quiet"
    return (f'<td role="cell" class="chart-slot" data-series="{n}"{side}'
            f'{_style(start=start, size=end - start, end=end, **place)}>'
            f'<span class="chart-bar"></span>'
            f'<span class="chart-value{quiet}">{html.escape(series.texts[i])}'
            f'</span></td>')


def _bars(chart: Chart, room: Room, line: int | None) -> str:
    """
    Standing up when the names and numbers fit under and on the bars, lying
    down when they do not, and with an axis when there are too many for that.
    """
    upright = _Plot(chart, room, axis=False)
    if upright.fits():
        return upright.bars(line)
    if len(chart.points) * len(chart.series) <= _MOST_ROWS:
        return _lying(chart, room, line)
    return _Plot(chart, room).bars(line)


def _lying(chart: Chart, room: Room, line: int | None) -> str:
    """Bars from left to right, each point's name in front of its own."""
    f, count = room.font, len(chart.series)
    top = round(f * 2.0)
    slot = (100 - top / room.height * 100) / len(chart.points)
    thick = min(slot * 0.78 / count, f * 1.9 / room.height * 100)
    longest = max(_width_of(p, room) for p in chart.points) * 1.08 + f
    names = min(longest, room.width * 0.4)
    # A long name takes a second line when its row is tall enough for one.
    wraps = longest > names and slot * room.height / 100 >= 2.5 * f
    texts = max(_width_of(t, room) for s in chart.series for t in s.texts) + f
    values = [v for s in chart.series for v in s.values if v is not None]
    low, high = min(0.0, *values), max(0.0, *values)
    start = names + (texts if low < 0 else 0)
    wide = max(room.width - start - (texts if high > 0 else 0), room.width * 0.1)

    def x(value: float) -> float:
        return (start + (value - low) / ((high - low) or 1) * wide) / room.width * 100

    rows = []
    for i, name in enumerate(chart.points):
        middle = top / room.height * 100 + (i + 0.5) * slot
        cells = "".join(
            _bar_cell(s, n, i, x(min(0.0, s.values[i] or 0.0)),
                      x(max(0.0, s.values[i] or 0.0)), True,
                      y=middle + (n - 1 - count / 2) * thick, width=thick)
            for n, s in enumerate(chart.series, start=1))
        rows.append(f'<tr role="row"><th role="rowheader" scope="row"'
                    f' class="chart-point{" chart-long" if wraps else ""}"'
                    f'{_style(y=middle - slot / 2, width=slot)}>'
                    f'<span>{html.escape(name)}</span></th>{cells}</tr>')
    base = f'<span class="chart-base"{_style(x=x(0.0))}></span>'
    return _table(chart, room, line,
                  f'<caption class="chart-plot">{base}</caption>{_head(chart)}'
                  f'<tbody role="rowgroup">{"".join(rows)}</tbody>', "across",
                  top=f"{top}px", names=names / room.width * 100)


# ── Shares of a whole ────────────────────────────────────────────────────────

def _shares(chart: Chart, room: Room, line: int | None) -> str:
    series, f = chart.series[0], room.font
    total = sum(v or 0.0 for v in series.values)
    ring = round(min(room.height, room.width * 0.46))
    step = min(f * 2.3, room.height * 0.86 / len(chart.points))
    first = (room.height - step * len(chart.points)) / 2
    # Numbers that are percentages already are written on the ring as they are.
    given = chart.style.after.strip() == "%" and abs(total - 100) < 1.5

    drawn, rows, at = [], [], 0.0
    for i, (name, text, value) in enumerate(
            zip(chart.points, series.texts, series.values)):
        part = (value or 0.0) / total
        if part:
            drawn.append(_piece(i + 1, name, at, part, ring, room))
        middle = (at + part / 2) * 2 * math.pi
        at += part
        percent = f"{part * 100:.0f}%"
        on_ring = part >= 0.07 and ring >= f * 11
        share = text if given else percent
        top = first + i * step                  # the row it is written in
        place = _style(
            x=f"{ring * (0.5 + 0.39 * math.sin(middle)):.1f}px",
            y=f"{room.height / 2 - ring * 0.39 * math.cos(middle) - top:.1f}px")
        said = "" if given else (
            f'<span class="chart-value">{html.escape(text)}</span>')
        said += (f'<span class="chart-share{" chart-on" if on_ring else ""}"'
                 f'{place if on_ring else ""}>{html.escape(share)}</span>'
                 if value is not None else "")
        rows.append(
            f'<tr role="row" class="chart-part" data-series="{i + 1}"'
            f'{_style(y=f"{top:.1f}px", width=f"{step:.1f}px")}>'
            f'<th role="rowheader" scope="row" class="chart-point">'
            f'{html.escape(name)}</th><td role="cell">{said}</td></tr>')
    return _table(chart, room, line,
                  f'<caption class="chart-plot">{"".join(drawn)}</caption>'
                  f'{_head(chart)}<tbody role="rowgroup">{"".join(rows)}</tbody>',
                  ring=f"{ring}px")


def _piece(n: int, name: str, start: float, part: float, ring: int,
           room: Room) -> str:
    """One piece of the ring, from *start* round for *part* of it."""
    out, into = 50.0, 28.0
    # Half of the three pixels between two pieces, as an angle at each edge.
    gap = 0.0 if part > 0.995 else 150 / ring
    a, b = start * 2 * math.pi, (start + part) * 2 * math.pi

    def at(angle: float, radius: float, inward: int = 0) -> str:
        angle += inward * min(gap / radius, part * math.pi / 2)
        return (f"{50 + radius * math.sin(angle):.3f} "
                f"{50 - radius * math.cos(angle):.3f}")
    # In two arcs, because one cannot go all the way round.
    half = (a + b) / 2
    path = (f"M{at(a, out, 1)}A{out:g} {out:g} 0 0 1 {at(half, out)}"
            f"A{out:g} {out:g} 0 0 1 {at(b, out, -1)}L{at(b, into, -1)}"
            f"A{into:g} {into:g} 0 0 0 {at(half, into)}"
            f"A{into:g} {into:g} 0 0 0 {at(a, into, 1)}Z")
    return _svg("chart-piece", n, name, room, "0 0 100 100",
                f'<path d="{path}" fill="currentColor"/>')
