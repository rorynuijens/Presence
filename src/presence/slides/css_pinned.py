"""
css_pinned.py — One slide shown dark or light, whatever the theme is.

``<!-- theme: dark -->`` puts a slide on the theme's cover colours, and
``<!-- theme: light -->`` on its ordinary ones.  A theme that is dark itself
has no light colours to give, so there the built-in Light theme lends its
paper and ink.

The rest of the slide has to stay readable on what it lands on.  Code is
coloured for the theme's own background, so where the words would not show on
it, the slide borrows the code colours of the built-in theme of that side.
The properties are set on the slide, so a theme's ``theme.css`` picks them up
or overrules them.
"""

from __future__ import annotations

from . import colours
from .chart_colours import colour_properties
from .renderer import get_pygments_css
from .themes import BUILTIN_THEMES, Theme

#: The contrast ordinary text needs (WCAG AA).
_READABLE = 4.5


def pinned_rules(t: Theme) -> str:
    """The stylesheet's rules for slides pinned to dark or to light."""
    return _dark(t) + "\n" + _light(t)


def _dark(t: Theme) -> str:
    return _slide("dark", t, t.title_bg, t.title_fg, {"--p-fg": t.title_fg})


def _light(t: Theme) -> str:
    bg, fg = t.bg, t.fg
    accent, heading = t.accent, t.resolved_heading_color
    changed, words = {}, ""
    if _is_dark(t.bg):
        light = BUILTIN_THEMES["light"]
        bg, fg = light.bg, light.fg
        accent = heading = _darkened(t.accent, bg)
        changed = {"--p-bg": bg, "--p-fg": fg, "--p-accent": accent,
                   "--p-accent2": accent, "--p-heading": heading}
        # Said outright as well: a dark theme's own stylesheet often colours
        # these for its dark background, without the properties above.
        slide = '.slide[data-p-theme="light"]'
        words = f"""
{slide} h1, {slide} h2, {slide} h3,
{slide} strong, {slide} a {{
    color: {accent};
}}
"""
    # A cover has colours of its own, for its own background.
    changed |= {"--p-title-fg": fg, "--p-title-accent": heading}
    return _slide("light", t, bg, fg, changed) + words


def _slide(side: str, t: Theme, bg: str, fg: str, changed: dict[str, str]) -> str:
    """The rules for a slide pinned to *side*, with *fg* words on *bg*."""
    slide = f'.slide[data-p-theme="{side}"]'
    code = ""
    # A slide on the theme's own colours keeps the theme's own code.
    if (bg, fg) != (t.bg, t.fg) and colours.contrast_ratio(fg, t.code_bg) < _READABLE:
        lender = BUILTIN_THEMES[side]
        changed = changed | {"--p-code-bg": lender.code_bg}
        # The theme's own code colours are cleared first: one style may
        # colour a kind of word that the other leaves alone.
        code = f"""
{slide} .highlight,
{slide} .highlight span {{
    color: inherit;
    background: none;
}}

{get_pygments_css(lender.pygments_style, f"{slide} .highlight")}
"""
    if (bg, fg) != (t.bg, t.fg):
        accent = changed.get("--p-accent", t.accent)
        changed = changed | colour_properties(
            accent, changed.get("--p-accent2", t.resolved_accent2), fg, bg)
    properties = "".join(f"    {name}: {value};\n" for name, value in changed.items())
    return f"""{slide} {{
{properties}    background: {bg};
    color: {fg};
}}
{code}"""


def _is_dark(colour: str) -> bool:
    """Whether white shows better on *colour* than black does."""
    return (colours.contrast_ratio("#ffffff", colour)
            > colours.contrast_ratio("#000000", colour))


def _darkened(colour: str, bg: str) -> str:
    """*colour*, darkened no more than it takes to be read on *bg*."""
    rgba = colours.parse(colour)
    if rgba is None:
        return colour
    share = 1.0
    while share > 0:
        tried = colours.to_hex((*(round(c * share) for c in rgba[:3]), 1.0))
        if colours.contrast_ratio(tried, bg) >= _READABLE:
            return tried
        share -= 0.02
    return "#000000"
