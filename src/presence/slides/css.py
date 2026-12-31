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
from .chart_parts import FONT
from .css_chart import chart_rules
from .css_pictures import picture_rules
from .css_text import text_rules
from .files import read_text
from .themes import Theme

log = logging.getLogger(__name__)

# ── Colour validation ─────────────────────────────────────────────────────────

# Every colour from a theme goes through colours.safe() before it is written
# into the stylesheet; see slides/colours.py for what counts as one.
_safe_colour = colours.safe


def build_css(theme, width: int, height: int, logo_b64: str | None,
              logo_scale: float = 1.0, custom_css: str | None = None) -> str:
    """
    Build the complete CSS string for a slide deck.

    The slide and its words (css_text.py), pictures (css_pictures.py), one
    slide's own background and the footer, then the theme's own stylesheet,
    which is last so that it wins.

    *theme* may be a Theme dataclass instance or a legacy dict.  *custom_css*
    is used in place of the theme's own stylesheet when it is given.
    """
    t = _resolve(theme)

    css = "\n".join((
        text_rules(t, width, height,
                   _logo_css(height, width, logo_scale) if logo_b64 else ""),
        picture_rules(height),
        chart_rules(height, FONT),
        _slide_extras(width, height),
    ))

    custom = own_css(t) if custom_css is None else custom_css
    if custom.strip():
        # Strip @import rules to prevent network requests from
        # untrusted theme CSS (e.g. exfiltration via @import url(...)).
        custom = re.sub(r'@import\s[^;]*;?', '', custom, flags=re.IGNORECASE)
        css += ("\n\n/* ── Theme custom CSS ──────────────────── */\n"
                + custom)

    return css


def read_own_css(theme: Theme) -> str:
    """
    The stylesheet *theme* came with, or "" when it has none.

    Read as a deck is, so one from an older editor keeps its accents.
    Raises OSError or ValueError for one that cannot be read.
    """
    if not theme.custom_css_path:
        return ""
    try:
        return read_text(Path(theme.custom_css_path))[0]
    except FileNotFoundError:
        return ""


def own_css(theme: Theme) -> str:
    """The same, for drawing: "" when it cannot be read, said in the log."""
    try:
        return read_own_css(theme)
    except (OSError, ValueError) as e:
        log.warning("Cannot read custom CSS '%s': %s", theme.custom_css_path, e)
        return ""


# ── Private helpers ───────────────────────────────────────────────────────────

def _slide_extras(width: int, height: int) -> str:
    """One slide's own background, and the deck's footer."""
    return f"""/* ── Slide variants ────────────────────────────────────────────────────────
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


def _resolve(theme) -> Theme:
    """
    Accept either a Theme dataclass or a legacy dict, and return a Theme
    whose colour fields have all been validated against the CSS colour allowlist.

    Sanitising here — at the single entry point — means every downstream
    f-string interpolation here and in css_text.py is guaranteed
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
