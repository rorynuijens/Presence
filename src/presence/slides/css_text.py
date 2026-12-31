"""
css_text.py — The stylesheet's rules for the slide itself and the words on it.

The page, the cover, headings, lists, code, tables and the callout boxes.
Pictures are in ``css_pictures.py``, and ``css.py`` puts the two together.
"""

import re

from . import colours
from .chart_colours import colour_properties
from .css_pinned import pinned_rules
from .renderer import get_pygments_css
from .themes import Theme


def text_rules(t: Theme, width: int, height: int, logo_css: str) -> str:
    """
    The first part of the stylesheet, for a slide of *width* by *height*.

    *t* is a theme whose colours ``css.py`` has already checked, and
    *logo_css* the rule for the logo, or nothing.
    """
    font_face = t._font_face_css or ""
    pygments = get_pygments_css(t.pygments_style)
    # Icons come from the theme instance, so each theme may set its own.
    icons = t.callout_icons
    callouts = "\n".join(_callout_css(kind, t, width, height, icons[kind])
                         for kind in icons)
    body_px = int(t.base_size * (height / 720))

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

    charts = "\n".join(
        f"    {name + ':':<18}{value};" for name, value in
        colour_properties(t.accent, t.resolved_accent2, t.fg, t.bg).items())

    return f"""
{font_face}

:root {{
    --p-bg:           {t.bg};
    --p-fg:           {t.fg};
    --p-accent:       {t.accent};
    --p-accent2:      {t.resolved_accent2};
    --p-heading:      {t.resolved_heading_color};
    --p-code-bg:      {t.code_bg};
    --p-title-bg:     {t.title_bg};
    --p-title-fg:     {t.title_fg};
    --p-title-accent: {t.resolved_title_accent};
    --p-body-font:    {t.body_font};
    --p-heading-font: {t.resolved_heading_font};
    --p-mono-font:    {t.mono_font};
{charts}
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

{pinned_rules(t)}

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
"""


def _whole_px(value: float) -> str:
    """*value* in pixels, rounded to a whole pixel, as a CSS length."""
    return f"{round(value)}px"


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
