"""
css_chart.py — The stylesheet's rules for charts.

A chart is a table put in another shape (``chart_html.py``), so these rules
first take off whatever the theme gives a table, and then place each cell from
the measurements it carries.  The colours are ``chart_colours.py``'s.
"""

from __future__ import annotations

from .chart_colours import COLOURS

#: The room between a chart and a picture beside it, in letters' heights.
GAP = 2
#: How much is left of the pieces that do not stand out, next to one that does.
#: Their names and numbers stay as they were, so nothing needs this contrast.
QUIET = 0.35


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
    stacked = f'{chart}[data-chart="stacked"]'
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

/* What is bold in the table stands out: the rest turns quiet, and its own
   words are bold here too, so that it never is a matter of colour alone. */

{chart} strong {{ color: inherit; background: none; font: inherit; font-weight: 700; }}

{chart}[data-marked] .chart-bar,
{chart}[data-marked] .chart-dot,
{chart}[data-marked] .chart-line,
{chart}[data-marked] .chart-piece,
{shares}[data-marked] .chart-point::before {{ opacity: {QUIET}; }}

{chart}[data-marked] [data-strong] .chart-bar,
{chart}[data-marked] [data-strong] .chart-dot,
{chart}[data-marked] .chart-line[data-strong],
{chart}[data-marked] .chart-piece[data-strong],
{shares}[data-marked] [data-strong] .chart-point::before {{ opacity: 1; }}

{chart}[data-marked] .chart-total:not([data-strong]),
{shares}[data-marked] .chart-part:not([data-strong]) .chart-value {{ font-weight: 400; }}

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

/* Bars of parts: each number inside its part, and the total at the end. */

{stacked} .chart-bar, {stacked} [data-below] .chart-bar {{ border-radius: 0; }}
{stacked}:not([data-shape="across"]) [data-last] .chart-bar {{ border-radius: 4px 4px 0 0; }}
{stacked}[data-shape="across"] [data-last] .chart-bar {{ border-radius: 0 4px 4px 0; }}

{stacked} .chart-slot .chart-value:not(.chart-quiet) {{ color: var(--p-chart-on); }}
{stacked}[data-marked] .chart-slot:not([data-strong]) .chart-value:not(.chart-quiet) {{
    color: inherit;
}}

{stacked}:not([data-shape="across"]) .chart-slot .chart-value {{
    bottom: var(--p-chart-middle);
    margin-bottom: -{int(f * 0.65)}px;
}}

{chart} .chart-total {{ position: absolute; }}
{chart}:not([data-marked]) .chart-total, {chart} .chart-total[data-strong] {{ font-weight: 600; }}

{up} .chart-total {{
    left: var(--p-chart-x);
    width: var(--p-chart-width);
    bottom: var(--p-chart-end);
    margin-bottom: {int(f * 0.12)}px;
    text-align: center;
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

{stacked}[data-shape="across"] .chart-slot .chart-value {{
    left: var(--p-chart-start);
    width: var(--p-chart-size);
    margin-left: 0;
    text-align: center;
}}

{across} .chart-total {{
    left: var(--p-chart-end);
    top: var(--p-chart-y);
    margin: -{int(f * 0.65)}px 0 0 {int(f * 0.4)}px;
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

{shares}[data-marked] .chart-part:not([data-strong]) .chart-on {{ color: inherit; }}
"""
