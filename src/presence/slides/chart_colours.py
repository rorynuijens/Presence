"""
chart_colours.py — The colours a chart is drawn in.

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
