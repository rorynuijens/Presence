"""
css_pictures.py — The stylesheet's rules for slides with pictures on them.

One picture beside the words, two either side of them, and the gallery.
``slides/kinds/`` writes the markup these are keyed on.
"""


def picture_rules(height: int) -> str:
    """The rules for every picture arrangement on a slide *height* tall."""
    return f"""/* ── Image slide layout ────────────────────────────────────────────────── */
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
"""
