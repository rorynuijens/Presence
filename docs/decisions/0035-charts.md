# 0035 — A chart is a table

**Date:** 2026-12-30 (1.33). **Status:** in force.

`<!-- chart: bars -->` above an ordinary Markdown table draws that table as
`bars`, `lines` or `shares`. Nothing else is new in the text, so another
program shows a table, and so does Presence when it cannot draw it.

**The drawing is the table.** `chart_html.py` writes the same `table`, `th` and
`td`, and `css_chart.py` puts each cell in its place. A picture with a hidden
table beside it was the other choice: every number would be there twice, and a
theme could not touch it. Now a screen reader gets a table in the PDF and in
the HTML, with its headings, and nothing can disagree. The roles are written
out because a browser forgets that a table is one once it is `display: block`.
A number or name with no room on the chart is drawn in ink nobody can see:
WeasyPrint leaves transparent words out of the PDF altogether.

**Lines and rings are SVG, and carry their colour.** WeasyPrint gives an inline
SVG nothing from the stylesheet: `currentColor` is black there. So
`colours_in()` reads `--p-chart-1` to `--p-chart-6` back from the finished
stylesheet and writes them on the drawing. A theme that changes them changes
the lines too. This is the one colour that is written on an element.

**Six colours from two.** The accent, the second accent, then the shades of
those and of the ink that differ most from the ones before, also to someone
who does not tell red from green. Each has a contrast of 3:1 or more with the
slide (WCAG 1.4.11), in every theme and on a slide pinned to dark or light.
Shades are not enough on their own, so lines also have markers of their own
shape, there is always a key in the same order, and names and numbers are in
the ink's colour.

**Presence chooses the shape.** Bars stand up when their names and numbers fit
and lie down when they do not; the height is what the other words leave. A bar
always starts at zero. A line may start higher, and then its axis says so.

**A chart can hold only so much** (`MOST_POINTS`, `MOST_SERIES`): what the back
of a room can read. Above that, or with a cell that is not a number, the table
stays a table and the problem list says why.

**`1.234` can be read two ways.** Another number in the table settles it if it
can; otherwise the deck's `lang` does.

**Bold stands out** (1.36). Emphasis is what bold means in any Markdown program,
so there is no new mark for it. The other pieces are drawn at about a third of
their strength, below the 3:1 above: their names and numbers stay in full ink,
and what stands out is bold as well, so nothing depends on seeing the shade.

**Stacked bars add up** (1.36). The total is the one number that is not in the
table, so it is written only when every number has the same unit, and not when
each bar is 100%. A part too thin for its number is drawn without one.

**A chart goes beside two lines of words or more** (1.36), where it was under
them and lost its height. The words are on the left, wherever they were
written, and `|||` overrules it. It stays below when the words, the names or
the number of points do not fit half a slide.

**The theme's words are measured** (1.36). A chart needs a height before its
slide is laid out, so the room the words take is worked out from the height of
one line of each kind. One guess for all themes clipped charts in seven of
them, whose headings are taller. `chart_measure.py` lays out a small deck once
per stylesheet, in the worker, only for a deck with a chart, and remembers it.
Always assuming the tallest heading would have made every other theme's charts
lower for nothing.

**Not built:** series that appear one step at a time, and numbers from a CSV
file. Neither was missed.

No library was added. Matplotlib alone would have been larger than what ruled
out maths (0018).
