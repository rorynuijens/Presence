"""
css.py — Generate the CSS stylesheet for a slide deck.

build_css() is the single public function.  It accepts a Theme object
(or a legacy dict for backward compatibility) and returns a complete CSS
string ready to be embedded in the HTML document.
"""

import dataclasses
import logging
import re
from pathlib import Path

from . import colours
from .themes import Theme
from .renderer import get_pygments_css

log = logging.getLogger(__name__)

# ── Colour validation ─────────────────────────────────────────────────────────

# Every colour from a theme goes through colours.safe() before it is written
# into the stylesheet; see slides/colours.py for what counts as one.
_safe_colour = colours.safe


def build_css(theme, width: int, height: int, logo_b64: str | None,
              logo_scale: float = 1.0) -> str:
    """
    Build the complete CSS string for a slide deck.

    Assembles sections in order: variables, base, typography, content,
    code, image-layout, text-alignment, two-image, font-face, pygments,
    logo, callouts, then appends any per-theme custom CSS file.

    *theme* may be a Theme dataclass instance or a legacy dict.
    """
    t = _resolve(theme)

    font_face   = t._font_face_css or ""
    pygments    = get_pygments_css(t.pygments_style)
    logo_css    = _logo_css(height, width, logo_scale) if logo_b64 else ""

    # Icons come from the theme instance, so each theme may set its own.
    icons = t.callout_icons
    callouts = "\n".join(
        _callout_css(kind, t, width, height, icons[kind])
        for kind in icons
    )

    heading_font = t.resolved_heading_font
    body_font    = t.body_font
    mono_font    = t.mono_font
    heading_col  = t.resolved_heading_color
    title_accent = t.resolved_title_accent

    font_scale = height / 720
    body_px    = int(t.base_size * font_scale)

    # Headings are tracked in, by -0.02em (h1) and -0.03em (the cover h1),
    # written as whole pixels.  WeasyPrint 70 underestimates the width of a
    # line whose letter-spacing resolves to an awkward fraction of a pixel
    # (-1.08px, -2.37px), and a flex item is sized from that estimate: every
    # such heading came out a line taller than its text, and a centred cover
    # title wrapped a word early.  Whole pixels were clean in every case
    # measured; THEME-CONTRACT.md section 5 has the numbers.
    h1_px          = int(height * 0.075)
    title_h1_px    = int(height * 0.11)
    h1_tracking    = _whole_px(h1_px * -0.02)
    title_tracking = _whole_px(title_h1_px * -0.03)

    css = f"""
{font_face}

:root {{
    --p-bg:           {t.bg};
    --p-fg:           {t.fg};
    --p-accent:       {t.accent};
    --p-accent2:      {t.resolved_accent2};
    --p-heading:      {heading_col};
    --p-code-bg:      {t.code_bg};
    --p-title-bg:     {t.title_bg};
    --p-title-fg:     {t.title_fg};
    --p-title-accent: {title_accent};
    --p-body-font:    {body_font};
    --p-heading-font: {heading_font};
    --p-mono-font:    {mono_font};
}}

@page {{
    size: {width}px {height}px;
    margin: 0;
}}

* {{
    box-sizing: border-box;
    margin: 0;
    padding: 0;
}}

body {{
    font-family: var(--p-body-font);
    background: var(--p-bg);
    color: var(--p-fg);
}}

/* ── Base slide ────────────────────────────────────────────────────────── */

.slide {{
    width: {width}px;
    height: {height}px;
    padding: {int(height * 0.08)}px {int(width * 0.08)}px;
    padding-bottom: {int(height * 0.11)}px;
    display: flex;
    flex-direction: column;
    justify-content: center;
    background: var(--p-bg);
    page-break-after: always;
    overflow: hidden;
    position: relative;
}}

.slide:last-child {{
    page-break-after: auto;
}}

/* ── Not yet revealed ──────────────────────────────────────────────────────
   A slide with reveal steps is laid out once and written out once per step,
   with the blocks that have not arrived yet carrying this class.  Hidden
   rather than removed, so nothing above them moves as they arrive — and a
   theme may say otherwise: `.slide .not-yet {{ opacity: .15 }}` dims the
   rest of the slide instead of hiding it, and is a house style's to make. */

.slide .not-yet {{
    visibility: hidden;
}}

/* ── Progress bar ──────────────────────────────────────────────────────── */

.progress-bar-track {{
    position: absolute;
    bottom: 0;
    left: 0;
    right: 0;
    height: {int(height * 0.008)}px;
    background: {colours.with_alpha(t.accent, 0x33 / 255)};
}}

.progress-bar-fill {{
    height: 100%;
    width: var(--p-progress, 0%);
    background: var(--p-accent);
}}

/* ── Logo watermark ────────────────────────────────────────────────────── */

{logo_css}

/* ── Title slide ───────────────────────────────────────────────────────── */

.slide.title-slide {{
    background: var(--p-title-bg);
    color: var(--p-title-fg);
    align-items: center;
    justify-content: center;
    text-align: center;
    padding: {int(height * 0.1)}px {int(width * 0.12)}px;
}}

.slide.title-slide h1 {{
    font-family: var(--p-heading-font);
    font-size: {title_h1_px}px;
    color: var(--p-title-accent);
    margin-bottom: {int(height * 0.04)}px;
    line-height: 1.05;
    letter-spacing: {title_tracking};
}}

.slide.title-slide p,
.slide.title-slide h2,
.slide.title-slide h3 {{
    color: var(--p-title-fg);
    opacity: 0.75;
    font-size: {int(height * 0.038)}px;
    font-weight: 400;
    margin-bottom: {int(height * 0.015)}px;
}}

.slide.title-slide .slide-number,
.slide.title-slide .progress-bar-track {{
    display: none;
}}

.slide.title-slide .title-meta {{
    margin-top: {int(height * 0.05)}px;
    font-size: {int(height * 0.028)}px;
    opacity: 0.5;
    color: var(--p-title-fg);
}}

/* ── Per-slide appearance override ─────────────────────────────────────── */

.slide[data-p-theme="dark"] {{
    background: {t.title_bg};
    color: {t.title_fg};
}}

.slide[data-p-theme="light"] {{
    background: {t.bg};
    color: {t.fg};
}}

/* ── Typography ────────────────────────────────────────────────────────── */

h1 {{
    font-family: var(--p-heading-font);
    font-size: {h1_px}px;
    color: var(--p-heading);
    margin-bottom: {int(height * 0.03)}px;
    line-height: 1.1;
    font-weight: 900;
    letter-spacing: {h1_tracking};
}}

h2 {{
    font-family: var(--p-heading-font);
    font-size: {int(height * 0.055)}px;
    color: var(--p-heading);
    margin-bottom: {int(height * 0.025)}px;
    line-height: 1.2;
    font-weight: 900;
}}

h3 {{
    font-family: var(--p-heading-font);
    font-size: {int(height * 0.042)}px;
    color: var(--p-heading);
    margin-bottom: {int(height * 0.02)}px;
    font-weight: 800;
}}

p {{
    font-size: {body_px}px;
    line-height: 1.6;
    margin-bottom: {int(height * 0.02)}px;
}}

ul, ol {{
    font-size: {int(body_px * 0.94)}px;
    padding-left: {int(width * 0.04)}px;
    margin-bottom: {int(height * 0.02)}px;
    line-height: 1.7;
}}

li {{
    margin-bottom: {int(height * 0.008)}px;
}}

/* ── Two-column layout ─────────────────────────────────────────────────── */

.two-col {{
    display: flex;
    align-items: flex-start;
    width: 100%;
}}

.two-col > .col {{
    flex: 1;
    min-width: 0;
}}

.two-col > .col:first-child {{
    margin-right: {int(width * 0.04)}px;
}}

/* ── Code ──────────────────────────────────────────────────────────────── */

code {{
    font-family: var(--p-mono-font);
    font-size: 0.9em;
    background: var(--p-code-bg);
    padding: 0.1em 0.4em;
    border-radius: 3px;
}}

pre {{
    background: var(--p-code-bg);
    padding: {int(height * 0.025)}px {int(width * 0.03)}px;
    border-radius: 6px;
    overflow: hidden;
    margin: {int(height * 0.015)}px 0;
}}

pre code {{
    font-size: {int(height * 0.028)}px;
    background: none;
    padding: 0;
    line-height: 1.5;
    display: block;
}}

.highlight {{
    background: var(--p-code-bg);
    padding: {int(height * 0.025)}px {int(width * 0.03)}px;
    border-radius: 6px;
    overflow: hidden;
    margin: {int(height * 0.015)}px 0;
}}

.highlight pre {{
    background: none;
    padding: 0;
    border: none;
    margin: 0;
    border-radius: 0;
}}

.highlight pre code,
.highlight code {{
    font-size: {int(height * 0.028)}px;
    background: none;
    padding: 0;
    line-height: 1.5;
    display: block;
    border-radius: 0;
}}

{pygments}

/* ── Callout boxes ─────────────────────────────────────────────────────── */

{callouts}

/* ── Misc ──────────────────────────────────────────────────────────────── */

blockquote {{
    padding-left: {int(width * 0.03)}px;
    font-style: italic;
    opacity: 0.85;
    margin: {int(height * 0.015)}px 0;
}}

table {{
    border-collapse: collapse;
    width: 100%;
    font-size: {int(height * 0.030)}px;
    margin: {int(height * 0.015)}px 0;
}}

th {{
    background: var(--p-accent);
    color: var(--p-bg);
    padding: {int(height * 0.012)}px {int(width * 0.02)}px;
    text-align: left;
}}

td {{
    padding: {int(height * 0.01)}px {int(width * 0.02)}px;
}}

strong {{
    color: var(--p-accent);
    font-weight: 700;
}}

a {{
    color: var(--p-accent);
    text-decoration: none;
}}

.slide-number {{
    position: absolute;
    bottom: {int(height * 0.025)}px;
    right: {int(width * 0.04)}px;
    font-size: {int(height * 0.022)}px;
    opacity: 0.4;
}}

/* ── Image slide layout ────────────────────────────────────────────────── */
/*
 * Layout is driven by data attributes on .slide.has-image:
 *   data-img-pos   : left | right | top | bottom | background
 *   data-img-fit   : contain  (omitted = cover, the default)
 *   data-img-focal : focal-top | focal-center | focal-bottom
 *
 * The panel's geometry is here, keyed on data-img-pos.  html.py passes in only
 * the width layout.py measured, as --p-img-size, with --p-img-pad the matching
 * clearance for the text beside it — a percentage on the horizontal axis, and
 * pixels on the vertical, because a vertical padding percentage resolves
 * against the container's width rather than its height.
 *
 * Which is to say: a theme can rearrange any of this by overriding these
 * rules, and could not when they were inline styles.
 *
 * A picture used to carry a gradient of the theme's background across its
 * edge, to keep a caption legible on top of it.  Captions are gone and the
 * picture sits beside the words, so the edge is left hard.
 */

/* ── Image panel ── */

.slide.has-image .slide-image {{
    position: absolute;
    overflow: hidden;
    z-index: 0;
    transform: translateZ(0);
}}

/* ── Panel geometry, from the size layout.py chose ── */

.slide.has-image[data-img-pos="background"] .slide-image {{
    top: 0; left: 0; right: 0; bottom: 0;
    width: 100%; height: 100%;
}}

.slide.has-image[data-img-pos="right"] .slide-image {{
    top: 0; right: 0; bottom: 0;
    width: var(--p-img-size, 50%); height: 100%;
}}

.slide.has-image[data-img-pos="left"] .slide-image {{
    top: 0; left: 0; bottom: 0;
    width: var(--p-img-size, 50%); height: 100%;
}}

.slide.has-image[data-img-pos="top"] .slide-image {{
    top: 0; left: 0; right: 0;
    width: 100%; height: var(--p-img-size, 50%);
}}

.slide.has-image[data-img-pos="bottom"] .slide-image {{
    bottom: 0; left: 0; right: 0;
    width: 100%; height: var(--p-img-size, 50%);
}}

.slide.has-image[data-img-pos="right"]  .slide-text {{ padding-right:  var(--p-img-pad, 0); }}
.slide.has-image[data-img-pos="left"]   .slide-text {{ padding-left:   var(--p-img-pad, 0); }}
.slide.has-image[data-img-pos="top"]    .slide-text {{ padding-top:    var(--p-img-pad, 0); }}
.slide.has-image[data-img-pos="bottom"] .slide-text {{ padding-bottom: var(--p-img-pad, 0); }}

.slide.has-image .slide-image img {{
    position: absolute;
    top: 0; left: 0;
    width: 100%; height: 100%;
    object-fit: cover;
    object-position: center;
    display: block;
    opacity: var(--p-img-opacity, 1);
}}

/* ── Fit mode: contain — image letterboxes instead of cropping ── */

.slide.has-image[data-img-fit="contain"] .slide-image img {{
    object-fit: contain;
}}

/* ── Alignment — which part of a cropped picture survives the crop.
 *
 * Spelled `align-*` in the document and stored as `focal-*`, because that
 * is the attribute these rules have always been keyed on.  Only cover mode
 * has anything to shift: a letterboxed picture is entirely visible.
 */

.slide.has-image[data-img-focal="focal-top"]    .slide-image img {{ object-position: top; }}
.slide.has-image[data-img-focal="focal-bottom"] .slide-image img {{ object-position: bottom; }}
.slide.has-image[data-img-focal="focal-left"]   .slide-image img {{ object-position: left; }}
.slide.has-image[data-img-focal="focal-right"]  .slide-image img {{ object-position: right; }}
.slide.has-image[data-img-focal="focal-center"] .slide-image img {{ object-position: center; }}

/* The same two questions on the flanking pair and on a gallery cell, keyed
 * on the same names so a theme writes one rule rather than three.
 */

.slide.has-two-images [data-img-fit="contain"] img {{ object-fit: contain; }}
.slide.has-two-images [data-img-focal="focal-top"]    img {{ object-position: top; }}
.slide.has-two-images [data-img-focal="focal-bottom"] img {{ object-position: bottom; }}
.slide.has-two-images [data-img-focal="focal-left"]   img {{ object-position: left; }}
.slide.has-two-images [data-img-focal="focal-right"]  img {{ object-position: right; }}

.slide.has-gallery .gallery-cell[data-img-focal="focal-top"]    img {{ object-position: top; }}
.slide.has-gallery .gallery-cell[data-img-focal="focal-bottom"] img {{ object-position: bottom; }}
.slide.has-gallery .gallery-cell[data-img-focal="focal-left"]   img {{ object-position: left; }}
.slide.has-gallery .gallery-cell[data-img-focal="focal-right"]  img {{ object-position: right; }}

/* ── Text container ── */

.slide.has-image .slide-text {{
    position: relative;
    z-index: 2;
    width: 100%;
    height: 100%;
    display: flex;
    flex-direction: column;
    justify-content: center;
    box-sizing: border-box;
}}


/* ── Image slide — responsive text alignment ──────────────────────────────── */
/*
 * Text aligns away from the image so the composition has visual logic:
 *
 *  left image  → text pulls to the right (text-align: right, flex-end)
 *  right image → text pulls to the left  (text-align: left,  flex-start)
 *  top image   → text sits at the top of its strip, away from the image
 *                (justify-content: flex-start so text doesn't float in the
 *                middle of a large empty bottom zone)
 *  bottom image → text sits at the bottom of its strip, close to the image
 *                (justify-content: flex-end)
 *
 * align-items controls the cross-axis (horizontal for a column flex container).
 * WeasyPrint's flex support is partial; text-align is the reliable fallback,
 * and WeasyPrint is what lays out the strip, the room and the PDF alike.
 *
 * Headings, paragraphs and list items inherit text-align from their container
 * via the explicit rules below (some theme CSS sets text-align on h1/p directly
 * which would otherwise override the container's value).
 */

/* ── LEFT image: text aligns right ── */

.slide.has-image[data-img-pos="left"] .slide-text {{
    align-items: flex-end;
    text-align: right;
}}

.slide.has-image[data-img-pos="left"] .slide-text h1,
.slide.has-image[data-img-pos="left"] .slide-text h2,
.slide.has-image[data-img-pos="left"] .slide-text h3,
.slide.has-image[data-img-pos="left"] .slide-text h4,
.slide.has-image[data-img-pos="left"] .slide-text p,
.slide.has-image[data-img-pos="left"] .slide-text li,
.slide.has-image[data-img-pos="left"] .slide-text blockquote {{
    text-align: right;
}}

/* ── RIGHT image: text aligns left (default, stated explicitly for clarity) ── */

.slide.has-image[data-img-pos="right"] .slide-text {{
    align-items: flex-start;
    text-align: left;
}}

.slide.has-image[data-img-pos="right"] .slide-text h1,
.slide.has-image[data-img-pos="right"] .slide-text h2,
.slide.has-image[data-img-pos="right"] .slide-text h3,
.slide.has-image[data-img-pos="right"] .slide-text h4,
.slide.has-image[data-img-pos="right"] .slide-text p,
.slide.has-image[data-img-pos="right"] .slide-text li,
.slide.has-image[data-img-pos="right"] .slide-text blockquote {{
    text-align: left;
}}

/* ── TOP image: text centred in the bottom half ── */

.slide.has-image[data-img-pos="top"] .slide-text {{
    justify-content: center;
    align-items: center;
    text-align: center;
}}

.slide.has-image[data-img-pos="top"] .slide-text h1,
.slide.has-image[data-img-pos="top"] .slide-text h2,
.slide.has-image[data-img-pos="top"] .slide-text h3,
.slide.has-image[data-img-pos="top"] .slide-text h4,
.slide.has-image[data-img-pos="top"] .slide-text p,
.slide.has-image[data-img-pos="top"] .slide-text li,
.slide.has-image[data-img-pos="top"] .slide-text blockquote {{
    text-align: center;
}}

/* ── BOTTOM image: text centred in the top half ── */

.slide.has-image[data-img-pos="bottom"] .slide-text {{
    justify-content: center;
    align-items: center;
    text-align: center;
}}

.slide.has-image[data-img-pos="bottom"] .slide-text h1,
.slide.has-image[data-img-pos="bottom"] .slide-text h2,
.slide.has-image[data-img-pos="bottom"] .slide-text h3,
.slide.has-image[data-img-pos="bottom"] .slide-text h4,
.slide.has-image[data-img-pos="bottom"] .slide-text p,
.slide.has-image[data-img-pos="bottom"] .slide-text li,
.slide.has-image[data-img-pos="bottom"] .slide-text blockquote {{
    text-align: center;
}}

/* ── Two-image horizontal split: text centred in the middle strip ── */

.slide.has-two-images[data-split="h"] .slide-text {{
    align-items: center;
    text-align: center;
}}

.slide.has-two-images[data-split="h"] .slide-text h1,
.slide.has-two-images[data-split="h"] .slide-text h2,
.slide.has-two-images[data-split="h"] .slide-text h3,
.slide.has-two-images[data-split="h"] .slide-text p,
.slide.has-two-images[data-split="h"] .slide-text li {{
    text-align: center;
}}

/* ── Two-image vertical split: text centred in the middle band ── */

.slide.has-two-images[data-split="v"] .slide-text {{
    align-items: center;
    text-align: center;
}}

.slide.has-two-images[data-split="v"] .slide-text h1,
.slide.has-two-images[data-split="v"] .slide-text h2,
.slide.has-two-images[data-split="v"] .slide-text h3,
.slide.has-two-images[data-split="v"] .slide-text p,
.slide.has-two-images[data-split="v"] .slide-text li {{
    text-align: center;
}}

/* ── Two-image slide layout ────────────────────────────────────────────────── */
/*
 * .slide.has-two-images uses data-split="h" (horizontal: left+right) or
 * data-split="v" (vertical: top+bottom).
 *
 * data-size-a / data-size-b : 30 | 50 | 70  (each image's share)
 *
 * All percentages are literal so WeasyPrint needs no CSS custom properties.
 */

/* ── Shared: image panels absolutely positioned, text in normal flow ── */

.slide.has-two-images .slide-image-a,
.slide.has-two-images .slide-image-b {{
    position: absolute;
    overflow: hidden;
    z-index: 0;
}}

/* ── Panel geometry, from the sizes html.py passed in ── */

.slide.has-two-images[data-split="h"] .slide-image-a {{
    top: 0; left: 0; bottom: 0;
    width: var(--p-img-size, 30%); height: 100%;
}}

.slide.has-two-images[data-split="h"] .slide-image-b {{
    top: 0; right: 0; bottom: 0;
    width: var(--p-img-size, 30%); height: 100%;
}}

.slide.has-two-images[data-split="v"] .slide-image-a {{
    top: 0; left: 0; right: 0;
    width: 100%; height: var(--p-img-size, 30%);
}}

.slide.has-two-images[data-split="v"] .slide-image-b {{
    bottom: 0; left: 0; right: 0;
    width: 100%; height: var(--p-img-size, 30%);
}}

.slide.has-two-images[data-split="h"] .slide-text {{
    padding-left:  var(--p-img-pad-a, 0);
    padding-right: var(--p-img-pad-b, 0);
}}

.slide.has-two-images[data-split="v"] .slide-text {{
    padding-top:    var(--p-img-pad-a, 0);
    padding-bottom: var(--p-img-pad-b, 0);
}}

.slide.has-two-images .slide-image-a img,
.slide.has-two-images .slide-image-b img {{
    position: absolute;
    top: 0; left: 0;
    width: 100%; height: 100%;
    object-fit: cover;
    object-position: center;
    display: block;
    opacity: var(--p-img-opacity, 1);
}}

.slide.has-two-images .slide-text {{
    position: relative;
    z-index: 2;
    display: flex;
    flex-direction: column;
    justify-content: center;
    box-sizing: border-box;
    height: 100%;
}}

/* ── Gallery: any number of images the writer did not arrange ──────────── */

/* Row height is set inline, in pixels, by the renderer.  A percentage or a
   flex basis leaves the rows indefinite, and an image at height:100% inside an
   indefinite row collapses — the whole grid renders empty.  WeasyPrint lays
   out everything the writer, the room and the reader see, so this is not a
   workaround for a second engine: it is the grid's real requirement. */
.slide.has-gallery .gallery {{
    display: grid;
    gap: {int(height * 0.025)}px;
    width: 100%;
    grid-template-columns: var(--p-gallery-columns, repeat(2, 1fr));
    /* The row height must end up definite: an image at height:100% inside an
       indefinite row collapses, and WeasyPrint then renders the whole grid
       empty.  html.py measures it; overriding it with anything intrinsic
       (auto, min-content) empties the grid. */
    grid-auto-rows: var(--p-gallery-row, 200px);
}}

/* Cells share the space equally and crop rather than distort: a grid of
   pictures at different aspect ratios is unreadable if each one letterboxes
   itself. */
.slide.has-gallery .gallery-cell {{
    position: relative;
    overflow: hidden;
    min-height: 0;
}}

.slide.has-gallery .gallery-cell img {{
    width: 100%;
    height: 100%;
    object-fit: cover;
    display: block;
    opacity: var(--p-img-opacity, 1);
}}

/* A picture whose shape disagrees badly with its cell keeps its bars rather
   than losing most of itself to the crop; cell_fit() decides which, and says
   so on the cell. */
.slide.has-gallery .gallery-cell[data-fit="contain"] img {{
    object-fit: contain;
}}

.slide.has-gallery .gallery-cell[data-span="2"] {{
    grid-column: span 2;
}}

/* Text above the pictures, and only as much room as it needs. */
.slide.has-gallery .gallery-text {{
    flex: 0 0 auto;
    margin-bottom: {int(height * 0.03)}px;
}}

.slide.has-gallery .gallery-text > *:last-child {{
    margin-bottom: 0;
}}

/* ── Slide variants ────────────────────────────────────────────────────────
   `<!-- background: … -->` on one slide.  The colour is a measurement, so it
   arrives as --p-slide-bg; painting it is this rule's.  Last, so it outranks
   the cover's background and the per-slide theme override, and a theme's
   own stylesheet still comes after it.  `<!-- class: … -->` arrives as
   data-class, which is for a theme to key rules on; nothing here does. */

.slide[data-background] {{
    background: var(--p-slide-bg);
}}

/* ── Footer ────────────────────────────────────────────────────────────────
   The frontmatter's `footer:`, on every slide but the cover, in the lower
   padding beside the slide number and as quiet as it. */

.slide-footer {{
    position: absolute;
    bottom: {int(height * 0.025)}px;
    left: {int(width * 0.2)}px;
    right: {int(width * 0.2)}px;
    text-align: center;
    font-size: {int(height * 0.022)}px;
    opacity: 0.4;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}}
"""

    if t.custom_css_path:
        path = Path(t.custom_css_path)
        if path.exists():
            try:
                custom = path.read_text(encoding="utf-8")
                # Strip @import rules to prevent network requests from
                # untrusted theme CSS (e.g. exfiltration via @import url(...)).
                custom = re.sub(r'@import\s[^;]*;?', '', custom,
                                flags=re.IGNORECASE)
                css += (
                    "\n\n/* ── Theme custom CSS ──────────────────── */\n"
                    + custom
                )
            except OSError as e:
                log.warning("Cannot read custom CSS '%s': %s",
                            t.custom_css_path, e)

    return css


# ── Private helpers ───────────────────────────────────────────────────────────

def _resolve(theme) -> Theme:
    """
    Accept either a Theme dataclass or a legacy dict, and return a Theme
    whose colour fields have all been validated against the CSS colour allowlist.

    Sanitising here — at the single entry point — means every downstream
    f-string interpolation in build_css() and _callout_css() is guaranteed
    to receive a safe value, even if new colour fields are added in future.
    """
    if isinstance(theme, Theme):
        t = dataclasses.replace(theme)
    else:
        t = Theme()
        t.bg             = theme.get("bg",            t.bg)
        t.fg             = theme.get("fg",            t.fg)
        t.accent         = theme.get("accent",        t.accent)
        t.heading_color  = theme.get("heading_color", "")
        t.code_bg        = theme.get("code_bg",       t.code_bg)
        t.title_bg       = theme.get("title_bg",      t.title_bg)
        t.title_fg       = theme.get("title_fg",      t.title_fg)
        t.pygments_style = theme.get("pygments_style", t.pygments_style)
        t.callout_tip     = theme.get("callout_tip",     t.callout_tip)
        t.callout_info    = theme.get("callout_info",    t.callout_info)
        t.callout_warning = theme.get("callout_warning", t.callout_warning)
        t.callout_danger  = theme.get("callout_danger",  t.callout_danger)

    # Sanitise every colour field so CSS interpolation is always safe.
    # _safe_colour rejects values that break out of a CSS property context.
    t.bg            = _safe_colour(t.bg,            "#ffffff")
    t.fg            = _safe_colour(t.fg,            "#1a1a2e")
    t.accent        = _safe_colour(t.accent,        "#ba5d00")
    t.accent2       = _safe_colour(t.accent2 or t.accent, t.accent)
    t.heading_color = _safe_colour(t.heading_color, t.accent) if t.heading_color else ""
    t.code_bg       = _safe_colour(t.code_bg,       "#f0f4f8")
    t.title_bg      = _safe_colour(t.title_bg,      "#1a1a2e")
    t.title_fg      = _safe_colour(t.title_fg,      "#ffffff")
    t.title_accent  = _safe_colour(t.title_accent,  t.accent) if t.title_accent else ""

    # Sanitise callout colour triples
    for attr in ("callout_tip", "callout_info", "callout_warning", "callout_danger"):
        raw = getattr(t, attr)
        if isinstance(raw, (list, tuple)) and len(raw) == 3:
            setattr(t, attr, tuple(
                _safe_colour(c, "#888888") for c in raw
            ))

    return t


LOGO_SCALE_MIN, LOGO_SCALE_MAX = 0.5, 2.0


def _whole_px(value: float) -> str:
    """*value* in pixels, rounded to a whole pixel, as a CSS length."""
    return f"{round(value)}px"


def _logo_css(height: int, width: int, scale: float = 1.0) -> str:
    # The logo's height is the one size a writer sets (the panel's slider);
    # its width follows the picture's own shape.
    scale = max(LOGO_SCALE_MIN, min(LOGO_SCALE_MAX, float(scale)))
    return f"""
    .slide-logo {{
        position: absolute;
        bottom: {int(height * 0.03)}px;
        left: {int(width * 0.04)}px;
        height: {int(height * 0.06 * scale)}px;
        width: auto;
        opacity: 0.7;
        object-fit: contain;
    }}"""


def _callout_css(kind: str, t: Theme, width: int, height: int, icon: str) -> str:
    bg, fg, border = getattr(t, f"callout_{kind}")
    badge_size     = int(width * 0.024)
    # Sanitise the icon: strip all characters that could break out of the CSS
    # content: '...' string literal or affect the surrounding CSS structure.
    safe_icon = re.sub(r"[\x00-\x1f\"'\\{};<>]", "", icon)
    return f"""
    .callout-{kind} {{
        background: {bg};
        border-left: {int(width * 0.006)}px solid {border};
        border-radius: 0 6px 6px 0;
        padding: {int(height * 0.018)}px {int(width * 0.025)}px;
        margin: {int(height * 0.015)}px 0;
        position: relative;
    }}
    .callout-{kind}::before {{
        content: '{safe_icon}';
        position: absolute;
        left: -{int(width * 0.003) + int(width * 0.012)}px;
        top: 50%;
        margin-top: -{badge_size // 2}px;
        background: {border};
        color: {bg};
        width: {badge_size}px;
        height: {badge_size}px;
        border-radius: 50%;
        font-size: {int(height * 0.022)}px;
        font-weight: 700;
        line-height: {badge_size}px;
        text-align: center;
    }}
    .callout-{kind} p {{
        color: {fg};
        margin: 0;
        font-size: {int(height * 0.030)}px;
    }}
    .callout-{kind} strong {{
        color: {fg};
    }}"""
