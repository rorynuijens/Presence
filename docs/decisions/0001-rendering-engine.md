# 0001 — The rendering engine

**Date:** 2026-12-22. **Status:** in force. **Decided by Rory on 2026-12-22:
stay on WeasyPrint (option A), and evaluate the choice again once a year.**
The next review is due in December 2027. Start it by running the spike's
scripts again, against whatever WeasyPrint and WebKitGTK are current then.

This is the deliverable of refactor Phase 3 (`docs/REFACTOR-PLAN.md`). It
re-examines [0004](0004-weasyprint-not-webkit.md) with measurements. The
scripts that produced every number are in `spike/` on the branch
`spike/webkit-preview`, and their raw output is in `spike/results/`. The
measurements were taken on WeasyPrint 68.1. Presence moved to 70.0 the same
day, in 1.8.1. That changes one finding: 70 draws `box-shadow`, so a theme's
box shadows now appear in both engines. Neon's glow in `effects.png` is a
`text-shadow`, which 70 still drops.

**Recommendation: option A. Keep WeasyPrint and cache harder.** WebKit is
faster, but not by enough to pay for a second engine. A two-line cache
brings WeasyPrint down to a speed that keeps up with typing, and the output
stays identical.

## The options

| | Preview | Slideshow | PDF export | CLI |
|---|---|---|---|---|
| **A** | WeasyPrint, cached harder | built PDF pages | WeasyPrint | WeasyPrint |
| **B** | WebKit | WebKit | WeasyPrint | WeasyPrint |
| **C** | WebKit | WebKit | WebKit print | WeasyPrint |

## Speed: one keystroke to a new picture of the slide

A 40-slide deck with every layout and 2400×1600 photographs
(`spike/make_deck.py`). Each slide was edited in turn and re-rendered at the
strip's largest size (960 device pixels). The figures cover the render only;
the 150 ms `LIVE_MS` debounce comes on top in every case. Measured on this
machine, 120 samples each.

| Path | Median | p95 |
|---|---|---|
| Today: WeasyPrint live path | 120 ms | 207 ms |
| A: stylesheet parsed once ¹ | 74 ms | 155 ms |
| A: stylesheet parsed once, and screen-sized copies of the pictures ¹ | **73 ms** | **100 ms** |
| B: WebKit, reload the one-slide page and snapshot it | 43 ms | 71 ms |
| B: WebKit, patch the slide in place and snapshot it | 40 ms | 45 ms |
| B: WebKit, patch in place, on-screen view (no snapshot) | 27 ms | 40 ms |

¹ Measured without building the HTML; 3 ms added here so every row counts the
same steps.

Where today's 120 ms goes: WeasyPrint layout 60 ms, writing the PDF 32 ms,
Poppler raster 28 ms (120 ms at p95, from decoding full-size photographs),
HTML 3 ms. **Most of the layout time is re-parsing the 28 KB stylesheet**,
which travels inline in the page. Passed instead as one `weasyprint.CSS`
object built once, the stylesheet cuts layout from 53 to 16 ms, and the
picture and fold come out **identical on 80 of 80 renders**
(`spike/bench_css_cache.py`). The PDF write and the raster are the floor
WeasyPrint 68 leaves, because it can only paint to a PDF. A per-slide
HTML-hash → PNG cache serves a slide whose HTML has not changed in 2.7 ms
(cursor moves, a build landing). It cannot help the keystroke itself,
which always changes the slide.

## Memory, with the deck open

| | |
|---|---|
| WeasyPrint live path, whole benchmark run | 174 MB peak RSS |
| WebKit, one view holding all 40 slides | 364 MB PSS (this process plus WebKit's helpers) |
| WebKit, 40 views, one per strip thumbnail | 2.3 GB PSS, 241 processes |

The strip would have to be one view, or snapshots taken from one view. One
view per thumbnail is not an option.

## Fidelity: the same HTML through both engines

All 17 golden decks, fonts pinned as the golden tests pin them, each slide
compared at 1280×720 (`spike/fidelity.py`). Most slides differ on 0.1–0.5% of
pixels, and that is antialiasing (`agree.png`). Then all 27 installed themes,
with a five-slide deck (`spike/theme_sweep.py`). Every visible difference
found:

1. **Headings wrap in WeasyPrint and not in WebKit** (`letter-spacing.png`).
   This is a WeasyPrint bug, in 68.1 and still in 70.0, isolated: in a column flexbox, an item with
   *negative* `letter-spacing` is measured one line taller than it is, and
   when it is also centred, too narrow, so it really does wrap. The built-in
   stylesheet uses negative spacing on the cover title and on `h1`, and 15 of
   the 27 installed themes use it somewhere. So today **every cover title
   longer than a word or two wraps early, and every `h1` slide has a spare
   line of space under the heading**. This is a bug in the current output,
   whatever is decided here.
2. **An overfull slide shows different text** (`overflow.png`). WeasyPrint
   fragments it and shows the top. WebKit clips a `justify-content: center`
   box from both ends and shows the middle. Under B, the strip would show
   one part of the slide and the PDF another.
3. **WebKit draws what WeasyPrint drops** (`effects.png`). Neon's
   `text-shadow` glow appears on screen and is absent from the PDF. Four
   themes use `filter`, which WeasyPrint ignores. Themes were written and
   checked against WeasyPrint, so under B every such rule becomes a
   screen-only effect.
4. **WebKit synthesises italic when a theme font has none**, and WeasyPrint
   leaves the text upright (San Francisco's blockquote).
5. **List bullets** are a glyph in WeasyPrint and a drawn disc in WebKit, at a
   slightly different offset.

**Folds.** The fold can be measured in WebKit: `getBoundingClientRect()` on
the stamped blocks, using the same rule as `fold_line_for_page()`, agrees
with WeasyPrint on every golden slide that fits (`spike/folds.py`). On the
one that overflows, WebKit names a line where WeasyPrint's fold says nothing
and only `fragmented_slides()` catches it. So the box-tree argument in 0004
does not rule WebKit out by itself. Points 1–5 are what rule it out: under B
or C, the strip and the PDF would disagree in ways the writer can see.

## The presenter on a second screen

Tested in a nested mutter with two virtual monitors, on a private D-Bus, away
from the desktop session (`spike/second_screen.py`). `fullscreen_on_monitor()`
put a WebKit slideshow on the second output at the right size. But **it never
painted anything there except the slide's background colour**, on every run,
with and without WebKit's DMA-BUF renderer. The same view fullscreen on the
first output painted normally, and a plain GTK window on the second output
painted normally, with the frame clock at 60 Hz on both. This may be an
artefact of headless virtual outputs, but it is the exact risk 0004 records
(RHBZ #1386948/#1390607), and it cannot be ruled out here. **Hotplug was not
tested**: mutter adds a virtual monitor on demand only once a PipeWire
consumer attaches to it, and I could not attach one in this setup. This
machine has one physical display. `spike/second_screen.py` is the probe to
run with a real screen attached, unplugging it during the soak.

## WebKit print (option C)

`WebKit.PrintOperation` printed the 40-slide deck to 40 pages at the slide's
size in 1.3 s (`spike/print_pdf.py`). `presence-cli` takes 1.3 s for the same
deck. But the file is **45 MB against 7.5 MB**, because every JPEG is
re-encoded as Flate. It is **untagged**: no structure tree, so no reading
order and no alt text, which 1.1.0 shipped. It also has no reveal steps, and
no way to say which page a slide landed on. C would also leave the CLI on a
different engine from the app's own export.

## Size and sandbox

- **Flatpak size: no change.** The GNOME 50 runtime already ships WebKitGTK
  6.0 (`libwebkitgtk-6.0.so`, 94 MB, in the runtime, not in our bundle).
- **Sandbox: new work.** WebKit's web process runs in a sandbox of its own,
  which could not read a deck under `/tmp` until it was disabled for the
  measurements. Each deck folder would have to be added to it. Harder:
  WebKit's loads do not go through `SourcePolicy.fetcher()`, so the
  confinement 1.1.0 shipped (`slides/sources.py`) would have to be rebuilt in
  WebKit terms, with a URI scheme handler or content filters, and
  re-audited. The app would also run a JavaScript engine again: the page's
  own scripts stay off under its CSP, but the app drives the view with JS.

## Why A

- At 73 ms median and 100 ms p95, the live path keeps up with typing. The
  frame worker already drops superseded requests, so a burst of keystrokes
  costs one render, not one per key. With the 150 ms debounce in front, the
  writer waits about 225 ms under A and about 180 ms under B. Today it is
  about 270 ms. Lowering the debounce is worth more than either engine.
- A changes nothing a reader can see. The cached stylesheet is
  byte-identical, and the picture copies apply to the live strip only; the
  build, the slideshow and the PDF keep full-size pictures. B makes
  points 1–5 above into differences between the strip and the PDF, and the
  promise in `converter.py` is that they are the same picture.
- A keeps one engine, one theme contract, one source policy, the tagged PDF,
  and a presenter that draws textures.

## If A is chosen: what Phase 4 becomes

The plan's Phase 4 outline is written for B. For A it is smaller:

1. Hold the parsed stylesheet and its `FontConfiguration` in the render
   context. Build the `weasyprint.CSS` object with the deck's
   `SourcePolicy.fetcher()`, so a theme's `url()` and `@import` are checked
   as they are today. Stylesheets passed this way are the channel
   GHSA-jf6q-chmf-3h3v covered, which 70.0 fixed (`converter._render_context()`, keyed as it is now). Give it to
   `HTML(...).render(stylesheets=…)`, and leave the `<style>` out of the live
   page. The build may take the same path, since the output is identical.
2. Screen-sized copies of large pictures for the live path only, cached on
   the file's state. This one is a behaviour change to the strip's pixels,
   though not its layout, which reads each picture's shape and not its pixel
   count. The golden tests cover the build, not the live path, so it needs a
   test of its own.
3. The per-slide HTML-hash → PNG cache, for cursor moves.
4. **Target: keystroke → frame p95 ≤ 100 ms** on `spike/make_deck.py`'s deck,
   render only. Then see whether `LIVE_MS` can come down from 150. It is the
   bigger share of what the writer waits for.
5. `pagination.py` and `settle_clock.py` stay as they are.

Separately, whatever is decided: the negative `letter-spacing` bug (point 1)
should be fixed in `css.py`. Either write the cover and `h1` with no negative
spacing, or find a rule that keeps WeasyPrint's measurement honest. It moves
golden snapshots, so it needs its own PR and a stated reason.

## What would change this

A WeasyPrint release that paints to something other than PDF (that removes
the 30 ms PDF write and the raster). Or a measured second-screen run on real
hardware that paints, survives hotplug, and is combined with a decision to
let screen and paper differ.
