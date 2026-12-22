"""
Measure which CSS features the installed WeasyPrint draws, for THEME-CONTRACT.md.

    python build-aux/css_support.py

Section 5 of THEME-CONTRACT.md says what a theme's CSS can and cannot do.
That list is a measurement, not something anyone remembers, and it changes
when WeasyPrint does. Run this after every WeasyPrint upgrade and bring the
table into line with what it prints.

Each probe is a small page rendered twice: once without the feature and
once with it. If the two pictures are identical, the engine ignored the
feature. If they differ, it did something with it, and the probe's own
note says what to look at. A feature that changes nothing on a static
page (``@keyframes``, ``transition``) cannot be measured this way and is
not listed.
"""

from __future__ import annotations

import io
import sys

import weasyprint

try:
    import gi
    gi.require_version("Poppler", "0.18")
    from gi.repository import GLib, Poppler
    import cairo
except (ImportError, ValueError):
    sys.exit("Needs Poppler and pycairo to rasterize the probes.")

PAGE = """<style>
@page {{ size: 400px 300px; margin: 0 }}
* {{ margin: 0; padding: 0 }}
body {{ background: white; font: 20px sans-serif }}
.box {{ width: 120px; height: 60px; background: #2a6; margin: 40px; }}
{css}
</style>{body}"""

BOX = '<div class="box">Text</div>'
PROSE = ('<div class="p" style="width:260px; margin:20px">One two three four '
         'five six seven eight nine ten eleven twelve thirteen</div>')
GRID = ('<div class="g" style="display:grid; width:300px; height:200px; '
        'grid-template-columns:1fr 1fr; border:1px solid #000">'
        '<div class="box" style="margin:0">a</div></div>')

# name: (body, css without, css with)
PROBES: dict[str, tuple[str, str, str]] = {
    "box-shadow": (BOX, "", ".box { box-shadow: 10px 10px 0 #000 }"),
    "text-shadow": (BOX, "", ".box { text-shadow: 4px 4px 0 #f00 }"),
    "filter": (BOX, "", ".box { filter: blur(4px) }"),
    "backdrop-filter": (BOX, "", ".box { backdrop-filter: invert(1) }"),
    "mix-blend-mode": (BOX, "", ".box { mix-blend-mode: difference }"),
    "background-blend-mode": (BOX, ".box { background: linear-gradient(#f00, #00f), #2a6 }",
                              ".box { background: linear-gradient(#f00, #00f), #2a6;"
                              " background-blend-mode: difference }"),
    # Two positions on one stop.  The single-position spelling of the same
    # gradient always draws; this one is dropped whole, without a warning.
    "double-position colour stops": (BOX, "",
                                     ".box { background-image: linear-gradient("
                                     "to right, #f00 0 50%, #00f 50% 100%) }"),
    # A gradient in a small tile that does not repeat.  WeasyPrint lays the
    # gradient out in the tile and then paints past it, over the whole box:
    # one colour, so the only thing the tile could change is the clipping,
    # and it does not.  A url() picture is clipped as it should be.
    "background-size on a gradient": (BOX,
                                      ".box { background: linear-gradient(#f00, #f00) no-repeat }",
                                      ".box { background: linear-gradient(#f00, #f00) no-repeat;"
                                      " background-size: 20px 20px }"),
    "mask-image": (BOX, "", ".box { mask-image: linear-gradient(transparent, #000) }"),
    "clip-path": (BOX, "", ".box { clip-path: circle(20px) }"),
    "aspect-ratio": ('<div class="box" style="height:auto">x</div>',
                     "", ".box { aspect-ratio: 1 }"),
    "vw / vh": (BOX, "", ".box { width: 50vw }"),
    "writing-mode": (BOX, "", ".box { writing-mode: vertical-rl }"),
    "text-wrap: balance": (PROSE, "", ".p { text-wrap: balance }"),
    "display: contents": ('<div class="w" style="border:6px solid red; margin:20px">'
                          + BOX + "</div>", "", ".w { display: contents }"),
    "place-items": (GRID, "", ".g { place-items: center }"),
    "place-content": (GRID, "", ".g { place-content: center }"),
    "inset": ('<div style="position:relative; height:300px">'
              '<div class="box" style="position:absolute; margin:0">x</div></div>',
              "", ".box { inset: 100px auto auto 100px }"),
    "padding-block": (BOX, "", ".box { padding-block: 30px }"),
    "margin-inline": (BOX, "", ".box { margin-inline: 150px }"),
    "border-block": (BOX, "", ".box { border-block: 8px solid #000 }"),
    "rotate (standalone)": (BOX, "", ".box { rotate: 20deg }"),
    "scale (standalone)": (BOX, "", ".box { scale: 1.5 }"),
    "translate (standalone)": (BOX, "", ".box { translate: 60px 40px }"),
    # Drawn only if the 2-D part still moves the box: an engine that cannot
    # read the 3-D function drops the whole declaration.
    "transform: translateZ()": (BOX, "",
                                ".box { transform: translateX(30px) translateZ(10px) }"),
    "@supports": (BOX, "", "@supports (display: flex) { .box { background: #f00 } }"),
    "@layer": (BOX, "", "@layer one { .box { background: #f00 } }"),
    "@container": (BOX, "", "@container (min-width: 1px) { .box { background: #f00 } }"),
    "@media (feature)": (BOX, "", "@media (min-width: 1px) { .box { background: #f00 } }"),
    "@media screen": (BOX, "", "@media screen { .box { background: #f00 } }"),
    "@media print": (BOX, "", "@media print { .box { background: #f00 } }"),
}


def picture(css: str, body: str) -> bytes:
    pdf = weasyprint.HTML(string=PAGE.format(css=css, body=body)).write_pdf()
    doc = Poppler.Document.new_from_bytes(GLib.Bytes.new(pdf), None)
    page = doc.get_page(0)
    w, h = page.get_size()
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, int(w), int(h))
    ctx = cairo.Context(surface)
    page.render(ctx)
    out = io.BytesIO()
    surface.write_to_png(out)
    return bytes(surface.get_data())


def main() -> None:
    print(f"WeasyPrint {weasyprint.__version__}\n")
    width = max(len(n) for n in PROBES)
    for name, (body, without, with_) in PROBES.items():
        drawn = picture(without, body) != picture(with_, body)
        print(f"{name:<{width}}  {'drawn' if drawn else 'ignored'}")


if __name__ == "__main__":
    main()
