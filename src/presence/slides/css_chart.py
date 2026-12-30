"""
css_chart.py — The stylesheet's rules for charts, and their colours.

A chart is a table put in another shape (``chart_html.py``), so these rules
first take off whatever the theme gives a table, and then place each cell from
the measurements it carries.

A theme has two accents and a chart may need six colours.  The others are
shades of those two and of the ink, chosen as far apart as they will go, also
for someone who does not see red and green apart, and each of them visible on
the slide.
"""

from __future__ import annotations

import math
import re
from functools import lru_cache

from . import colours

#: How many colours a chart can ask for: as many as a ring has pieces.
COLOURS = 6
#: The room between a chart and a picture beside it, in letters' heights.
GAP = 2
#: The contrast a shape needs against what it is on (WCAG 1.4.11).
VISIBLE = 3.0
#: How different the first four colours have to be, on OKLab's scale.
_APART = 0.06
#: What a lit room adds to every colour, as a share of white.
_ROOM_LIGHT = 0.02

# What red-blind and green-blind eyes make of a colour, in linear light
# (Machado, Oliveira and Fernandes, 2009).
_EYES = (
    ((1, 0, 0), (0, 1, 0), (0, 0, 1)),
    ((0.152286, 1.052583, -0.204868), (0.114503, 0.786281, 0.099216),
     (-0.003882, -0.048116, 1.051998)),
    ((0.367322, 0.860646, -0.227968), (0.280085, 0.672501, 0.047413),
     (-0.011820, 0.042940, 0.968881)),
)


# ── Colours ──────────────────────────────────────────────────────────────────

@lru_cache(maxsize=128)
def chart_colours(accent: str, accent2: str, fg: str, bg: str) -> tuple[str, ...]:
    """
    Six colours for a chart on *bg*: the accent, then the second accent when
    it can be told from the first, then whichever shade differs most from
    those already taken.
    """
    paper = _mixed(bg, "#ffffff", 0)
    ink = _mixed(fg, paper, 0)
    tried = [_mixed(base, other, share)
             for base in (accent, accent2)
             for other in (ink, paper) for share in (0, 0.25, 0.5, 0.7)]
    tried += [_mixed(ink, paper, share) for share in (0, 0.25, 0.45)]
    first = [_visible(accent, ink, paper)]
    second = _visible(accent2, ink, paper)
    if difference(second, first[0]) >= 0.12:
        first.append(second)
    usable = _that_show(tried, paper) or [ink]
    chosen = _furthest_apart(first, usable)
    if _closest(chosen[:4]) < _APART:   # a strong colour leaves few that show
        usable += _that_show([_mixed(base, end, share)
                              for base in (accent, accent2, paper)
                              for end in ("#ffffff", "#000000")
                              for share in (0.4, 0.6, 0.8, 1)], paper)
        chosen = _furthest_apart(first, usable)
    return tuple(chosen)


def _furthest_apart(chosen: list[str], usable: list[str]) -> list[str]:
    chosen = list(chosen)
    while len(chosen) < COLOURS:
        chosen.append(max(usable, key=lambda c: min(
            difference(c, taken) for taken in chosen)))
    return chosen


def _closest(chosen: list[str]) -> float:
    return min(difference(one, other) for i, one in enumerate(chosen)
               for other in chosen[i + 1:])


_BLOCK_RE = re.compile(
    r'(:root|\.slide\[data-p-theme="(dark|light)"\])\s*\{([^{}]*)\}')
_COLOUR_RE = re.compile(r"--p-chart-([1-9])\s*:\s*([^;]+)")


@lru_cache(maxsize=16)
def colours_in(css: str, side: str = "") -> tuple[str, ...]:
    """
    The chart colours *css* has for a slide pinned to *side*, or for any slide.

    WeasyPrint gives an SVG no colour from the stylesheet, so a line or a
    piece of a ring has to carry its own.  They are read from the stylesheet
    itself, where a theme may have changed them.
    """
    found: dict[bool, dict[int, str]] = {False: {}, True: {}}
    for selector, pinned, rules in _BLOCK_RE.findall(css):
        if selector == ":root" or pinned == side:
            for n, value in _COLOUR_RE.findall(rules):
                rgba = colours.parse(value.strip())
                if rgba is not None:
                    found[bool(pinned)][int(n)] = colours.to_hex(rgba)
    ours = found[False] | found[True]
    return tuple(ours.get(n, "") for n in range(1, COLOURS + 1)) if ours else ()


def ink_on(colour: str) -> str:
    """Black or white, whichever is easier to read on *colour*."""
    return max("#ffffff", "#000000",
               key=lambda ink: colours.contrast_ratio(ink, colour))


def difference(one: str, other: str) -> float:
    """How different two colours are to whoever sees them least so (OKLab)."""
    return min(math.dist(_oklab(one, eye), _oklab(other, eye))
               for eye in range(len(_EYES)))


def _mixed(colour: str, other: str, share: float) -> str:
    """*colour* with *share* of *other* in it, both without see-through."""
    a = colours.parse(colour) or (0, 0, 0, 1.0)
    b = colours.parse(other) or (255, 255, 255, 1.0)
    share = max(share, 1 - a[3])
    return colours.to_hex(tuple(round(x * (1 - share) + y * share)
                                for x, y in zip(a[:3], b[:3])))


def _that_show(tried: list[str], paper: str) -> list[str]:
    return [c for c in dict.fromkeys(tried)
            if colours.contrast_ratio(c, paper) >= VISIBLE]


def _visible(colour: str, ink: str, paper: str) -> str:
    """*colour*, nearer to the ink by no more than it takes to be seen."""
    for step in range(21):
        tried = _mixed(colour, ink, step / 20)
        if colours.contrast_ratio(tried, paper) >= VISIBLE:
            return tried
    return ink


@lru_cache(maxsize=1024)
def _oklab(colour: str, eye: int) -> tuple[float, float, float]:
    rgba = colours.parse(colour) or (0, 0, 0, 1.0)
    light = [c / 255 / 12.92 if c <= 10 else ((c / 255 + 0.055) / 1.055) ** 2.4
             for c in rgba[:3]]
    # A lit room adds its own light, and then all nearly blacks look alike.
    r, g, b = (max(0.0, sum(m * c for m, c in zip(row, light))) + _ROOM_LIGHT
               for row in _EYES[eye])
    long = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    mid = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    short = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    return (0.2104542553 * long + 0.7936177850 * mid - 0.0040720468 * short,
            1.9779984951 * long - 2.4285922050 * mid + 0.4505937099 * short,
            0.0259040371 * long + 0.7827717662 * mid - 0.8086757660 * short)


def colour_properties(accent: str, accent2: str, fg: str, bg: str) -> dict[str, str]:
    """The chart's colours as custom properties, and what to write on each."""
    out = {}
    for n, colour in enumerate(chart_colours(accent, accent2, fg, bg), start=1):
        out[f"--p-chart-{n}"] = colour
        out[f"--p-chart-on-{n}"] = ink_on(colour)
    return out


# ── Rules ────────────────────────────────────────────────────────────────────

def chart_rules(height: int, font: float) -> str:
    """
    The rules for a chart on a slide *height* tall, in letters of *font* times
    that.
    """
    f = int(height * font)
    chart = "table.chart[data-chart]"
    up = f'{chart}:not([data-shape="across"]):not([data-chart="shares"])'
    across = f'{chart}[data-shape="across"]'
    shares = f'{chart}[data-chart="shares"]'
    series = "\n".join(
        f'{chart} [data-series="{n}"] {{ --p-chart-colour: var(--p-chart-{n}); '
        f'--p-chart-on: var(--p-chart-on-{n}); }}' for n in range(1, COLOURS + 1))
    return f"""/* ── Charts ───────────────────────────────────────────────────────────────
   `<!-- chart: bars -->` above a table.  The table is the chart: its cells
   are placed on it by the measurements they carry (--p-chart-…).  A theme
   restyles the pieces by their classes, and the colours with --p-chart-1 to
   --p-chart-{COLOURS}. */

{chart} {{
    display: block;
    position: relative;
    flex-shrink: 0;
    width: 100%;
    height: var(--p-chart-height);
    margin: {int(height * 0.015)}px 0 0;
    padding: 0;
    border: none;
    background: none;
    box-shadow: none;
    font-size: {f}px;
    line-height: 1.3;
}}

{chart} :is(caption, thead, tbody, tr, th, td) {{
    display: block;
    width: auto;
    margin: 0;
    padding: 0;
    border: none;
    border-radius: 0;
    background: none;
    box-shadow: none;
    color: inherit;
    font-family: var(--p-body-font);
    font-style: normal;
    font-size: {f}px;
    text-align: left;
    text-transform: none;
    letter-spacing: 0px;
    white-space: nowrap;
}}

{chart} td {{ font-weight: 400; }}
{chart} span {{ display: block; }}

{series}

/* The names of the series, with a sample of the colour when it is a key. */

{chart} .chart-corner {{
    position: absolute;
    bottom: 0;
    left: var(--p-chart-left, 0);
    right: 0;
    text-align: center;
    font-weight: 400;
    opacity: 0.75;
}}

{chart} thead tr {{
    display: flex;
    justify-content: flex-start;
    gap: {int(f * 1.4)}px;
}}

{chart} .chart-name {{ font-weight: 600; }}
{chart} .chart-key .chart-name {{ font-weight: 400; }}

{chart} .chart-key .chart-name::before {{
    content: "";
    display: inline-block;
    width: {int(f * 0.75)}px;
    height: {int(f * 0.75)}px;
    margin-right: {int(f * 0.4)}px;
    background: var(--p-chart-colour);
    border-radius: {int(f * 0.12)}px;
}}

/* Read by a screen reader and not by the room: a number the axis shows, or a
   name there is no space for.  Transparent text would be left out of the PDF. */

{chart} .chart-quiet {{ color: rgba(128, 128, 128, 0.004); }}

/* The plot: what is drawn behind the cells. */

{up} .chart-plot, {up} .chart-slot {{
    position: absolute;
    top: var(--p-chart-top);
    height: calc(var(--p-chart-height) - var(--p-chart-top) - var(--p-chart-bottom));
}}

{up} .chart-plot {{ left: 0; width: 100%; }}

{chart} .chart-rule, {chart} .chart-base {{
    position: absolute;
    left: var(--p-chart-left);
    right: 0;
    bottom: var(--p-chart-y);
    height: 0;
    border-top: 1px solid currentColor;
    opacity: 0.22;
}}

{chart} .chart-base {{ border-top-width: 2px; opacity: 0.6; }}
{chart} .chart-rule {{ opacity: 1; border-color: rgba(128, 128, 128, 0.35); }}

{chart} .chart-tick {{
    position: absolute;
    right: 100%;
    top: -{int(f * 0.65)}px;
    margin-right: {int(f * 0.5)}px;
    opacity: 0.8;
}}

{chart} .chart-line {{
    position: absolute;
    left: 0;
    top: 0;
    width: 100%;
    height: calc(var(--p-chart-height) - var(--p-chart-top) - var(--p-chart-bottom));
    color: var(--p-chart-colour);
}}

{up} .chart-point {{
    position: absolute;
    bottom: calc(var(--p-chart-bottom) - {int(f * 1.7)}px);
    left: var(--p-chart-x);
    width: var(--p-chart-width);
    text-align: center;
    font-weight: 400;
}}

/* Bars standing up. */

{up} .chart-slot {{ left: var(--p-chart-x); width: var(--p-chart-width); }}

{chart} .chart-bar {{ position: absolute; background: var(--p-chart-colour); }}

{up} .chart-bar {{
    left: 1px;
    right: 1px;
    bottom: var(--p-chart-start);
    height: var(--p-chart-size);
    border-radius: 4px 4px 0 0;
}}

{up} [data-below] .chart-bar {{ border-radius: 0 0 4px 4px; }}

{up} .chart-slot .chart-value {{
    position: absolute;
    left: -100%;
    right: -100%;
    bottom: var(--p-chart-end);
    margin-bottom: {int(f * 0.12)}px;
    text-align: center;
}}

{up} [data-below] .chart-value {{
    bottom: var(--p-chart-start);
    margin-bottom: -{int(f * 1.4)}px;
}}

/* Points on a line, each series with a shape of its own. */

{chart} .chart-at {{
    position: absolute;
    left: var(--p-chart-x);
    top: calc(var(--p-chart-top) + (var(--p-chart-height) - var(--p-chart-top)
              - var(--p-chart-bottom)) * var(--p-chart-down));
    width: 0;
    height: 0;
}}

{chart} .chart-dot {{
    position: absolute;
    left: -{int(f * 0.32)}px;
    top: -{int(f * 0.32)}px;
    width: {int(f * 0.32) * 2}px;
    height: {int(f * 0.32) * 2}px;
    border-radius: 50%;
    background: var(--p-chart-colour);
}}

{chart}[data-chart="lines"] [data-series="1"].chart-name::before {{ border-radius: 50%; }}
{chart} [data-series="2"] .chart-dot {{ border-radius: 0; }}
{chart} [data-series="3"] .chart-dot,
{chart}[data-chart="lines"] [data-series="3"].chart-name::before {{
    border-radius: 0;
    transform: rotate(45deg);
}}
{chart} [data-series="4"] .chart-dot,
{chart}[data-chart="lines"] [data-series="4"].chart-name::before {{
    border-radius: 50%;
    background: var(--p-bg);
    border: {max(2, int(f * 0.17))}px solid var(--p-chart-colour);
}}

{chart} .chart-at .chart-value {{
    position: absolute;
    left: -{f * 5}px;
    width: {f * 10}px;
    bottom: {int(f * 0.45)}px;
    text-align: center;
}}

{chart} .chart-at[data-below] .chart-value {{
    bottom: auto;
    top: {int(f * 0.45)}px;
}}

/* Room between a chart and the picture next to it. */

.has-image[data-img-pos="left"] {chart} {{
    margin-left: {f * GAP}px;
    width: calc(100% - {f * GAP}px);
}}

.has-image[data-img-pos="right"] {chart} {{ width: calc(100% - {f * GAP}px); }}

/* Bars lying down. */

{across} .chart-plot {{
    position: absolute;
    top: var(--p-chart-top);
    bottom: 0;
    left: 0;
    width: 100%;
    height: calc(var(--p-chart-height) - var(--p-chart-top));
}}

{across} .chart-base {{
    left: var(--p-chart-x);
    right: auto;
    top: 0;
    bottom: 0;
    height: auto;
    border-top: none;
    border-left: 2px solid currentColor;
}}

{across} .chart-corner {{
    top: 0;
    bottom: auto;
    left: 0;
    right: auto;
    width: var(--p-chart-names);
    padding-right: {int(f * 0.7)}px;
    text-align: right;
}}

{across} thead tr {{ padding-left: var(--p-chart-names); }}

{across} .chart-point {{
    position: absolute;
    left: 0;
    top: var(--p-chart-y);
    height: var(--p-chart-width);
    width: var(--p-chart-names);
    padding-right: {int(f * 0.7)}px;
    text-align: right;
    font-weight: 400;
}}

{across} .chart-point span {{
    position: absolute;
    top: 50%;
    left: 0;
    right: {int(f * 0.7)}px;
    margin-top: -{int(f * 0.65)}px;
    overflow: hidden;
    text-overflow: ellipsis;
}}

{across} .chart-long {{
    display: flex;
    align-items: center;
    justify-content: flex-end;
    line-height: 1.15;
}}

{across} .chart-long span {{
    position: static;
    margin: 0;
    overflow: visible;
    white-space: normal;
}}

{across} .chart-slot {{
    position: absolute;
    left: 0;
    width: 100%;
    top: var(--p-chart-y);
    height: var(--p-chart-width);
}}

{across} .chart-bar {{
    top: 1px;
    bottom: 1px;
    left: var(--p-chart-start);
    width: var(--p-chart-size);
    border-radius: 0 4px 4px 0;
}}

{across} [data-below] .chart-bar {{ border-radius: 4px 0 0 4px; }}

{across} .chart-value {{
    position: absolute;
    left: var(--p-chart-end);
    top: 50%;
    margin: -{int(f * 0.65)}px 0 0 {int(f * 0.4)}px;
}}

{across} [data-below] .chart-value {{
    left: 0;
    width: var(--p-chart-start);
    margin-left: -{int(f * 0.4)}px;
    text-align: right;
}}

/* Shares of a whole: a ring, and the names beside it. */

{shares} .chart-plot {{
    position: absolute;
    left: 0;
    top: 50%;
    width: var(--p-chart-ring);
    height: var(--p-chart-ring);
    margin-top: calc(var(--p-chart-ring) / -2);
}}

{shares} .chart-piece {{
    position: absolute;
    left: 0;
    top: 0;
    width: var(--p-chart-ring);
    height: var(--p-chart-ring);
    color: var(--p-chart-colour);
}}

{shares} thead {{ position: absolute; color: rgba(128, 128, 128, 0.004); }}
{shares} thead .chart-corner {{ position: static; opacity: 1; }}

{shares} .chart-part {{
    position: absolute;
    left: 0;
    right: 0;
    top: var(--p-chart-y);
    height: var(--p-chart-width);
}}

{shares} .chart-part .chart-point, {shares} .chart-part td {{ display: inline; }}

{shares} .chart-part .chart-point {{
    margin-left: calc(var(--p-chart-ring) + {f * 2}px);
    font-weight: 400;
}}

{shares} .chart-part .chart-point::before {{
    content: "";
    display: inline-block;
    width: {int(f * 0.75)}px;
    height: {int(f * 0.75)}px;
    margin-right: {int(f * 0.6)}px;
    background: var(--p-chart-colour);
    border-radius: {int(f * 0.12)}px;
}}

{shares} .chart-value, {shares} .chart-share {{
    display: inline;
    margin-left: {int(f * 0.7)}px;
    font-weight: 600;
}}

{shares} .chart-value + .chart-share:not(.chart-on) {{ font-weight: 400; opacity: 0.75; }}

/* A share on its own piece of the ring. */

{shares} .chart-on {{
    display: block;
    position: absolute;
    left: var(--p-chart-x);
    top: var(--p-chart-y);
    width: {f * 4}px;
    margin: -{int(f * 0.65)}px 0 0 -{f * 2}px;
    text-align: center;
    color: var(--p-chart-on);
}}
"""
