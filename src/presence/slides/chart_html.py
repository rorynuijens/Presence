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
from dataclasses import replace

from .chart import BARS, LINES, SHARES, STACKED, Chart, Series
from .chart_parts import (Room, drawing, heading, measures, on_axis, spelled,
                          strong_attr, table_of, ticks_for, total_texts,
                          width_of)

#: The most of the width a ring takes; the rest is for its names.
_RING = 0.46
#: More bars than this do not each get a row of their own.
_MOST_ROWS = 16


def draw(chart: Chart, room: Room, line: int | None = None) -> str:
    """*chart* as HTML, with the line of the document it came from."""
    if chart.kind == STACKED and len(chart.series) == 1:
        chart = replace(chart, kind=BARS)       # there is nothing to stack
    if chart.kind in (BARS, STACKED):
        return _bars(chart, room, line)
    if chart.kind == LINES:
        return _Plot(chart, room).lines(line)
    return _shares(chart, room, line)


def fits(chart: Chart, room: Room) -> bool:
    """
    Whether *chart* can be read in *room*, which is only part of a slide.

    Its words are what gives way: beside a ring, or in front of bars.
    """
    names = max(width_of(p, room) for p in chart.points)
    texts = max(width_of(t, room) for s in chart.series for t in s.texts)
    if chart.kind == SHARES:
        # The sample of its colour, the number and the share come with it.
        return names + texts + room.font * 7 <= room.width * (1 - _RING)
    keys = sum(width_of(s.name, room) + room.font * 2.6 for s in chart.series)
    if keys > room.width:
        return False
    if chart.kind == LINES:
        return True
    upright = _Plot(chart, room, axis=False)
    return upright.fits() or names <= room.width * 0.4


# ── Bars and lines: a plot with points along it ──────────────────────────────

class _Plot:
    """Where everything goes on a plot with its points from left to right."""

    def __init__(self, chart: Chart, room: Room, axis: bool = True) -> None:
        self.chart, self.room = chart, room
        f = room.font
        self.stacked = chart.kind == STACKED
        self.totals = total_texts(chart)
        values = (chart.totals() if self.stacked else
                  [v for s in chart.series for v in s.values if v is not None])
        low, high = min(values), max(values)
        # A bar has to start at zero to be true; a line may start higher, and
        # its axis says so.
        if chart.kind != LINES or low < 0 < high or high - low >= abs(high) * 0.4:
            low, high = min(low, 0.0), max(high, 0.0)
        self.axis = axis
        self.ticks = ticks_for(low, high) if axis else []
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
        self.left = max((width_of(on_axis(t, self.ticks, chart.style), room)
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
        names = max(width_of(p, self.room) for p in self.chart.points)
        values = max(width_of(t, self.room)
                     for s in self.chart.series for t in s.texts)
        if self.stacked:
            ends = max(width_of(t, self.room) for t in self.totals)
            return (names <= self.slot * 0.96 and ends <= self.slot * 0.9
                    and values <= self.bar * 0.94)
        bars = len(self.chart.series)
        return (names <= self.slot * 0.96
                and values <= min(self.slot * 0.84 / bars, self.bar * 1.7))

    @property
    def bar(self) -> float:
        """How wide a bar is, in pixels.  Numbers go inside a stacked one."""
        if self.stacked:
            return min(self.slot * 0.76, self.room.slide * 0.15)
        return min(self.slot * 0.76 / len(self.chart.series),
                   self.room.slide * 0.1)

    @property
    def every(self) -> int:
        """Of how many points one is named, so that no two names touch."""
        widest = max(width_of(p, self.room) for p in self.chart.points)
        return max(1, math.ceil((widest + self.room.font * 0.5) / self.slot))

    def scale(self) -> str:
        """The lines across with their numbers, and the line at zero."""
        lines = "".join(
            f'<span class="chart-rule"{measures(y=self.y(tick))}>'
            f'<span class="chart-tick">'
            f'{html.escape(on_axis(tick, self.ticks, self.chart.style))}'
            f'</span></span>' for tick in self.ticks)
        base = min(max(0.0, self.low), self.high)
        return f'{lines}<span class="chart-base"{measures(y=self.y(base))}></span>'

    def frame(self, line: int | None, drawn: str, rows: str, shape: str) -> str:
        return table_of(
            self.chart, self.room, line,
            f'<caption class="chart-plot">{self.scale()}{drawn}</caption>'
            f'{heading(self.chart)}<tbody role="rowgroup">{rows}</tbody>', shape,
            top=f"{self.top}px", bottom=f"{self.bottom}px",
            left=self.left / self.room.width * 100)

    def rows(self, cell) -> str:
        """One row per point, its cells made by *cell*(series, n, point)."""
        out, every = [], self.every
        # Of the names there is room for, one is a name that stands out.
        bold = self.chart.strong_points
        first = min(bold, default=0) % every
        for i, name in enumerate(self.chart.points):
            quiet = "" if i % every == first else " chart-quiet"
            wide = self.slot * every / self.room.width * 100
            cells = "".join(cell(s, n, i) for n, s in
                            enumerate(self.chart.series, start=1))
            out.append(
                f'<tr role="row"><th role="rowheader" scope="row"'
                f' class="chart-point{quiet}"'
                f'{measures(x=self.x(i) - wide / 2, width=wide)}>'
                f'{spelled(name, i in bold)}</th>{cells}</tr>')
        return "".join(out)

    # ── Bars, standing up ────────────────────────────────────────────────────

    def shown(self, n: int, i: int, wide: float) -> bool:
        """
        Whether a number that stands out is written where the axis tells the
        others: when it fits in *wide* pixels, or has nothing beside it.
        """
        strong = self.chart.strong
        if (n, i) not in strong:
            return False
        beside = {(m, j) for m in range(len(self.chart.series))
                  for j in (i - 1, i, i + 1)} - {(n, i)}
        text = width_of(self.chart.series[n].texts[i], self.room)
        return text <= wide or not beside & strong

    def bars(self, line: int | None) -> str:
        if self.stacked:
            return self.stacks(line)
        bar = self.bar / self.room.width * 100
        count = len(self.chart.series)

        def cell(series: Series, n: int, i: int) -> str:
            value = series.values[i]
            left = self.x(i) + (n - 1 - count / 2) * bar
            return _bar_cell(series, n, i, self.y(min(0.0, value or 0.0)),
                             self.y(max(0.0, value or 0.0)),
                             not self.axis or self.shown(n - 1, i, self.bar),
                             (n - 1, i) in self.chart.strong, x=left, width=bar)
        return self.frame(line, "", self.rows(cell), "up")

    def stacks(self, line: int | None) -> str:
        """The numbers of each point on top of each other, and their total."""
        bar = self.bar / self.room.width * 100
        parts = [_parts(self.chart, i) for i in range(len(self.chart.points))]

        def cell(series: Series, n: int, i: int) -> str:
            start, end, last = parts[i][n - 1]
            low, high = self.y(start), self.y(end)
            tall = (high - low) / 100 * self.height
            fits = (tall >= 1.2 * self.room.font
                    and width_of(series.texts[i], self.room) <= self.bar * 0.96)
            return _part_cell(series, n, i, low, high, 2 / self.height * 100,
                              fits, last, (n - 1, i) in self.chart.strong,
                              x=self.x(i) - bar / 2, width=bar)
        wide = self.slot / self.room.width * 100
        totals = "" if self.axis else "".join(
            f'<span class="chart-total"{strong_attr(i in self.chart.strong_points)}'
                     f' aria-hidden="true"'
            f'{measures(x=self.x(i) - wide / 2, width=wide, end=self.y(total))}>'
            f'{html.escape(text)}</span>' for i, (text, total) in
            enumerate(zip(self.totals, self.chart.totals())) if text)
        return self.frame(line, totals, self.rows(cell), "up")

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
            strong = (n - 1, i) in self.chart.strong
            quiet = ("" if written or (one and i == last[id(series)])
                     or self.shown(n - 1, i, self.slot * 0.9) else " chart-quiet")
            alone = strong and not self.chart.all_strong(n - 1)
            dot = ('<span class="chart-dot"></span>' if alone
                   or len(series.values) <= 24 or i == last[id(series)] else "")
            # In a dip the line comes from above, so the number goes below.
            beside = [v for v in series.values[max(0, i - 1):i + 2]
                      if v is not None]
            dip = value == min(beside) < max(beside) and 0 < i < len(
                series.values) - 1
            side = ' data-below=""' if dip and self.y(value) > 12 else ""
            return (f'<td role="cell" class="chart-at" data-series="{n}"'
                    f'{strong_attr(strong)}{side}'
                    f'{measures(x=self.x(i), down=f"{1 - self.y(value) / 100:.4f}")}>{dot}'
                    f'<span class="chart-value{quiet}">'
                    f'{spelled(series.texts[i], strong)}</span></td>')
        drawn = "".join(self._line(s, n)
                        for n, s in enumerate(self.chart.series, start=1))
        return self.frame(line, drawn, self.rows(cell), "")

    def fits_above(self) -> bool:
        widest = max(width_of(t, self.room)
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
        return drawing("chart-line", n, series.name, self.room,
                    f"0 0 {width} {height}", lines, self.chart.all_strong(n - 1))


def _empty(n: int) -> str:
    return f'<td role="cell" class="chart-none" data-series="{n}"></td>'


def _bar_cell(series: Series, n: int, i: int, start: float, end: float,
              written: bool, strong: bool, **place: float) -> str:
    """One bar from *start* to *end* percent of the plot, and its number."""
    value = series.values[i]
    if value is None:
        return _empty(n)
    below = value < 0
    side = ' data-below=""' if below else ""
    quiet = "" if written else " chart-quiet"
    return (f'<td role="cell" class="chart-slot" data-series="{n}"'
            f'{strong_attr(strong)}{side}'
            f'{measures(start=start, size=end - start, end=end, **place)}>'
            f'<span class="chart-bar"></span>'
            f'<span class="chart-value{quiet}">{spelled(series.texts[i], strong)}'
            f'</span></td>')


def _parts(chart: Chart, i: int) -> list[tuple[float, float, bool]]:
    """
    Where each series' part of the *i*-th stacked bar starts and ends, and
    whether it is the bar's last.
    """
    values = [s.values[i] or 0.0 for s in chart.series]
    last = max((n for n, value in enumerate(values) if value), default=-1)
    out, at = [], 0.0
    for n, value in enumerate(values):
        out.append((at, at + value, n == last))
        at += value
    return out


def _part_cell(series: Series, n: int, i: int, start: float, end: float,
               gap: float, fits: bool, last: bool, strong: bool,
               **place: float) -> str:
    """
    One part of a stacked bar, with its number inside when it *fits*, and
    *gap* percent of the plot between it and the next.
    """
    if series.values[i] is None:
        return _empty(n)
    size = end - start
    if not last:
        size = max(size - gap, size / 2)
    quiet = "" if fits else " chart-quiet"
    last_part = ' data-last=""' if last else ""
    return (f'<td role="cell" class="chart-slot" data-series="{n}"'
            f'{strong_attr(strong)}{last_part}'
            f'{measures(start=start, size=size, middle=start + size / 2, **place)}>'
            f'<span class="chart-bar"></span>'
            f'<span class="chart-value{quiet}">{spelled(series.texts[i], strong)}'
            f'</span></td>')


def _bars(chart: Chart, room: Room, line: int | None) -> str:
    """
    Standing up when the names and numbers fit under and on the bars, lying
    down when they do not, and with an axis when there are too many for that.
    """
    upright = _Plot(chart, room, axis=False)
    if upright.fits():
        return upright.bars(line)
    rows = 1 if chart.kind == STACKED else len(chart.series)
    if len(chart.points) * rows <= _MOST_ROWS:
        return _lying(chart, room, line)
    return _Plot(chart, room).bars(line)


def _lying(chart: Chart, room: Room, line: int | None) -> str:
    """Bars from left to right, each point's name in front of its own."""
    stacked = chart.kind == STACKED
    f, count = room.font, 1 if stacked else len(chart.series)
    top = round(f * 2.0)
    slot = (100 - top / room.height * 100) / len(chart.points)
    thick = min(slot * 0.78 / count, f * 1.9 / room.height * 100)
    longest = max(width_of(p, room) for p in chart.points) * 1.08 + f
    names = min(longest, room.width * 0.4)
    # A long name takes a second line when its row is tall enough for one.
    wraps = longest > names and slot * room.height / 100 >= 2.5 * f
    totals = total_texts(chart)
    written = totals if stacked else [t for s in chart.series for t in s.texts]
    texts = max(width_of(t, room) for t in written) + f
    values = (chart.totals() if stacked else
              [v for s in chart.series for v in s.values if v is not None])
    low, high = min(0.0, *values), max(0.0, *values)
    start = names + (texts if low < 0 else 0)
    wide = max(room.width - start - (texts if high > 0 else 0), room.width * 0.1)

    def x(value: float) -> float:
        return (start + (value - low) / ((high - low) or 1) * wide) / room.width * 100

    def bar(s: Series, n: int, i: int, middle: float) -> str:
        strong = (n - 1, i) in chart.strong
        if not stacked:
            return _bar_cell(s, n, i, x(min(0.0, s.values[i] or 0.0)),
                             x(max(0.0, s.values[i] or 0.0)), True, strong,
                             y=middle + (n - 1 - count / 2) * thick, width=thick)
        first, end, last = _parts(chart, i)[n - 1]
        fits = (width_of(s.texts[i], room) + f * 0.4
                <= (x(end) - x(first)) / 100 * room.width
                and thick * room.height / 100 >= 1.1 * f)
        return _part_cell(s, n, i, x(first), x(end), 2 / room.width * 100, fits,
                          last, strong, y=middle - thick / 2, width=thick)

    rows, ends = [], ""
    for i, name in enumerate(chart.points):
        middle = top / room.height * 100 + (i + 0.5) * slot
        cells = "".join(bar(s, n, i, middle)
                        for n, s in enumerate(chart.series, start=1))
        if totals[i]:
            # Its place is a share of the plot, which starts below the key.
            y = (middle / 100 * room.height - top) / (room.height - top) * 100
            ends += (f'<span class="chart-total"{strong_attr(i in chart.strong_points)}'
                     f' aria-hidden="true"'
                     f'{measures(end=x(chart.totals()[i]), y=y)}>'
                     f'{html.escape(totals[i])}</span>')
        rows.append(f'<tr role="row"><th role="rowheader" scope="row"'
                    f' class="chart-point{" chart-long" if wraps else ""}"'
                    f'{measures(y=middle - slot / 2, width=slot)}>'
                    f'<span>{spelled(name, i in chart.strong_points)}</span></th>'
                    f'{cells}</tr>')
    base = f'<span class="chart-base"{measures(x=x(0.0))}></span>'
    return table_of(chart, room, line,
                  f'<caption class="chart-plot">{base}{ends}</caption>{heading(chart)}'
                  f'<tbody role="rowgroup">{"".join(rows)}</tbody>', "across",
                  top=f"{top}px", names=names / room.width * 100)


# ── Shares of a whole ────────────────────────────────────────────────────────

def _shares(chart: Chart, room: Room, line: int | None) -> str:
    series, f = chart.series[0], room.font
    total = sum(v or 0.0 for v in series.values)
    ring = round(min(room.height, room.width * _RING))
    step = min(f * 2.3, room.height * 0.86 / len(chart.points))
    first = (room.height - step * len(chart.points)) / 2
    # Numbers that are percentages already are written on the ring as they are.
    given = chart.style.after.strip() == "%" and abs(total - 100) < 1.5

    drawn, rows, at = [], [], 0.0
    for i, (name, text, value) in enumerate(
            zip(chart.points, series.texts, series.values)):
        part = (value or 0.0) / total
        strong = (0, i) in chart.strong
        if part:
            drawn.append(_piece(i + 1, name, at, part, ring, room, strong))
        middle = (at + part / 2) * 2 * math.pi
        at += part
        percent = f"{part * 100:.0f}%"
        on_ring = part >= 0.07 and ring >= f * 11
        share = text if given else percent
        top = first + i * step                  # the row it is written in
        place = measures(
            x=f"{ring * (0.5 + 0.39 * math.sin(middle)):.1f}px",
            y=f"{room.height / 2 - ring * 0.39 * math.cos(middle) - top:.1f}px")
        said = "" if given else (
            f'<span class="chart-value">{spelled(text, strong)}</span>')
        said += (f'<span class="chart-share{" chart-on" if on_ring else ""}"'
                 f'{place if on_ring else ""}>{spelled(share, strong)}</span>'
                 if value is not None else "")
        rows.append(
            f'<tr role="row" class="chart-part" data-series="{i + 1}"'
            f'{strong_attr(strong)}'
            f'{measures(y=f"{top:.1f}px", width=f"{step:.1f}px")}>'
            f'<th role="rowheader" scope="row" class="chart-point">'
            f'{spelled(name, strong)}</th><td role="cell">{said}</td></tr>')
    return table_of(chart, room, line,
                  f'<caption class="chart-plot">{"".join(drawn)}</caption>'
                  f'{heading(chart)}<tbody role="rowgroup">{"".join(rows)}</tbody>',
                  ring=f"{ring}px")


def _piece(n: int, name: str, start: float, part: float, ring: int,
           room: Room, strong: bool) -> str:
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
    return drawing("chart-piece", n, name, room, "0 0 100 100",
                f'<path d="{path}" fill="currentColor"/>', strong)
