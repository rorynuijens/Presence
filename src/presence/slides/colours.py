"""
colours.py — What a colour is, decided once.

Three places used to answer this, and they disagreed: the stylesheet's
injection guard, the slide background's and the theme editor's contrast
check.  The two guards accepted any three to eight hex digits (``#abcde`` is
not a colour) and any word at all, the first allowed spaces around a value
and the second did not, and the contrast check read only hex, so a theme
written with ``navy`` or ``rgb(…)`` could not be graded.  Here the allowlist
is exactly what :func:`parse` can read, so anything that reaches a
stylesheet can also be measured.

Accepted: ``#rgb``, ``#rgba``, ``#rrggbb``, ``#rrggbbaa``; ``rgb(r, g, b)``
and ``rgba(r, g, b, a)`` with whole-number channels 0–255 and an alpha
from 0 to 1; the CSS named colours, in any case; and ``transparent``.
Surrounding spaces are allowed and dropped.  No GTK, no Pillow.
"""

from __future__ import annotations

import logging
import re

log = logging.getLogger(__name__)

# The CSS named colours (CSS Color 4), as #rrggbb.
NAMED: dict[str, str] = {
    "aliceblue": "#f0f8ff", "antiquewhite": "#faebd7", "aqua": "#00ffff",
    "aquamarine": "#7fffd4", "azure": "#f0ffff", "beige": "#f5f5dc",
    "bisque": "#ffe4c4", "black": "#000000", "blanchedalmond": "#ffebcd",
    "blue": "#0000ff", "blueviolet": "#8a2be2", "brown": "#a52a2a",
    "burlywood": "#deb887", "cadetblue": "#5f9ea0", "chartreuse": "#7fff00",
    "chocolate": "#d2691e", "coral": "#ff7f50", "cornflowerblue": "#6495ed",
    "cornsilk": "#fff8dc", "crimson": "#dc143c", "cyan": "#00ffff",
    "darkblue": "#00008b", "darkcyan": "#008b8b", "darkgoldenrod": "#b8860b",
    "darkgray": "#a9a9a9", "darkgreen": "#006400", "darkgrey": "#a9a9a9",
    "darkkhaki": "#bdb76b", "darkmagenta": "#8b008b",
    "darkolivegreen": "#556b2f", "darkorange": "#ff8c00",
    "darkorchid": "#9932cc", "darkred": "#8b0000", "darksalmon": "#e9967a",
    "darkseagreen": "#8fbc8f", "darkslateblue": "#483d8b",
    "darkslategray": "#2f4f4f", "darkslategrey": "#2f4f4f",
    "darkturquoise": "#00ced1", "darkviolet": "#9400d3",
    "deeppink": "#ff1493", "deepskyblue": "#00bfff", "dimgray": "#696969",
    "dimgrey": "#696969", "dodgerblue": "#1e90ff", "firebrick": "#b22222",
    "floralwhite": "#fffaf0", "forestgreen": "#228b22", "fuchsia": "#ff00ff",
    "gainsboro": "#dcdcdc", "ghostwhite": "#f8f8ff", "gold": "#ffd700",
    "goldenrod": "#daa520", "gray": "#808080", "green": "#008000",
    "greenyellow": "#adff2f", "grey": "#808080", "honeydew": "#f0fff0",
    "hotpink": "#ff69b4", "indianred": "#cd5c5c", "indigo": "#4b0082",
    "ivory": "#fffff0", "khaki": "#f0e68c", "lavender": "#e6e6fa",
    "lavenderblush": "#fff0f5", "lawngreen": "#7cfc00",
    "lemonchiffon": "#fffacd", "lightblue": "#add8e6",
    "lightcoral": "#f08080", "lightcyan": "#e0ffff",
    "lightgoldenrodyellow": "#fafad2", "lightgray": "#d3d3d3",
    "lightgreen": "#90ee90", "lightgrey": "#d3d3d3", "lightpink": "#ffb6c1",
    "lightsalmon": "#ffa07a", "lightseagreen": "#20b2aa",
    "lightskyblue": "#87cefa", "lightslategray": "#778899",
    "lightslategrey": "#778899", "lightsteelblue": "#b0c4de",
    "lightyellow": "#ffffe0", "lime": "#00ff00", "limegreen": "#32cd32",
    "linen": "#faf0e6", "magenta": "#ff00ff", "maroon": "#800000",
    "mediumaquamarine": "#66cdaa", "mediumblue": "#0000cd",
    "mediumorchid": "#ba55d3", "mediumpurple": "#9370db",
    "mediumseagreen": "#3cb371", "mediumslateblue": "#7b68ee",
    "mediumspringgreen": "#00fa9a", "mediumturquoise": "#48d1cc",
    "mediumvioletred": "#c71585", "midnightblue": "#191970",
    "mintcream": "#f5fffa", "mistyrose": "#ffe4e1", "moccasin": "#ffe4b5",
    "navajowhite": "#ffdead", "navy": "#000080", "oldlace": "#fdf5e6",
    "olive": "#808000", "olivedrab": "#6b8e23", "orange": "#ffa500",
    "orangered": "#ff4500", "orchid": "#da70d6", "palegoldenrod": "#eee8aa",
    "palegreen": "#98fb98", "paleturquoise": "#afeeee",
    "palevioletred": "#db7093", "papayawhip": "#ffefd5",
    "peachpuff": "#ffdab9", "peru": "#cd853f", "pink": "#ffc0cb",
    "plum": "#dda0dd", "powderblue": "#b0e0e6", "purple": "#800080",
    "rebeccapurple": "#663399", "red": "#ff0000", "rosybrown": "#bc8f8f",
    "royalblue": "#4169e1", "saddlebrown": "#8b4513", "salmon": "#fa8072",
    "sandybrown": "#f4a460", "seagreen": "#2e8b57", "seashell": "#fff5ee",
    "sienna": "#a0522d", "silver": "#c0c0c0", "skyblue": "#87ceeb",
    "slateblue": "#6a5acd", "slategray": "#708090", "slategrey": "#708090",
    "snow": "#fffafa", "springgreen": "#00ff7f", "steelblue": "#4682b4",
    "tan": "#d2b48c", "teal": "#008080", "thistle": "#d8bfd8",
    "tomato": "#ff6347", "turquoise": "#40e0d0", "violet": "#ee82ee",
    "wheat": "#f5deb3", "white": "#ffffff", "whitesmoke": "#f5f5f5",
    "yellow": "#ffff00", "yellowgreen": "#9acd32",
}

_HEX_RE = re.compile(r"#(?:[0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})")
_RGB_RE = re.compile(
    r"rgb\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*\)"
    r"|rgba\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,"
    r"\s*(0|1|0?\.\d+|1\.0+)\s*\)",
    re.IGNORECASE,
)

RGBA = tuple  # (r, g, b, a): channels 0–255 as ints, alpha 0.0–1.0


def parse(value: object) -> RGBA | None:
    """*value* as ``(r, g, b, a)``, or None when it is not an accepted colour."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if _HEX_RE.fullmatch(text):
        digits = text[1:]
        if len(digits) <= 4:
            digits = "".join(c * 2 for c in digits)
        r, g, b = (int(digits[i:i + 2], 16) for i in (0, 2, 4))
        a = int(digits[6:8], 16) / 255 if len(digits) == 8 else 1.0
        return (r, g, b, a)
    m = _RGB_RE.fullmatch(text)
    if m:
        parts = m.groups()
        channels = [int(p) for p in (parts[:3] if parts[0] else parts[3:6])]
        if any(c > 255 for c in channels):
            return None
        a = 1.0 if parts[0] else float(parts[6])
        return (*channels, a)
    lower = text.lower()
    if lower == "transparent":
        return (0, 0, 0, 0.0)
    if lower in NAMED:
        return parse(NAMED[lower])
    return None


def is_colour(value: object) -> bool:
    """Whether *value* is a colour this app will write into a stylesheet."""
    return parse(value) is not None


def safe(value: object, fallback: str = "#000000") -> str:
    """
    *value* (without surrounding spaces) if it is an accepted colour, or
    *fallback*.  Every colour a theme or a deck supplies goes through this
    before it is written into CSS, so a value like
    ``"red; } body { display:none; } .x {"`` never escapes its property.
    """
    if is_colour(value):
        return value.strip()
    log.warning("Colour value rejected: %r", value)
    return fallback


def with_alpha(value: object, alpha: float) -> str:
    """
    *value* see-through by *alpha* (0.0–1.0), as a colour a stylesheet reads.

    A ``#rrggbb`` value gets two hex digits on the end, exactly as it is
    written; anything else, a colour name, ``rgb()``, a short or already
    see-through hex, is rewritten as ``rgba()`` with its own alpha scaled.
    Appending digits to those made ``teal33`` or ``#abc33``, which no
    stylesheet reads, so whatever used it simply disappeared.  A value that
    is not a colour gives ``transparent``.
    """
    rgba = parse(value)
    if rgba is None:
        return "transparent"
    alpha = max(0.0, min(1.0, alpha))
    text = str(value).strip()
    if len(text) == 7 and _HEX_RE.fullmatch(text):
        return f"{text}{round(alpha * 255):02x}"
    r, g, b, a = rgba
    return f"rgba({r}, {g}, {b}, {round(a * alpha, 3):g})"


def to_hex(rgba: RGBA) -> str:
    """``#rrggbb`` for the colour's channels (alpha is left out)."""
    r, g, b = rgba[:3]
    return f"#{int(r):02x}{int(g):02x}{int(b):02x}"


def from_floats(red: float, green: float, blue: float) -> str:
    """
    ``#rrggbb`` for channels given as 0.0–1.0, as a colour picker reports
    them.  Rounded, not truncated: 128/255 is 0.50196…, which truncates to
    127, so a colour read back from a picker drifted darker each time.
    """
    return to_hex(tuple(max(0, min(255, round(c * 255)))
                        for c in (red, green, blue)))


def _over(top: RGBA, under: tuple) -> tuple:
    """*top* composited over the opaque colour *under*, as 0–255 floats."""
    a = top[3]
    return tuple(top[i] * a + under[i] * (1 - a) for i in range(3))


def _luminance(rgb: tuple) -> float:
    def lin(c: float) -> float:
        c /= 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = rgb
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def contrast_ratio(fg: str, bg: str) -> float:
    """
    The WCAG contrast ratio of *fg* on *bg*, from 1 to 21.

    A see-through background is read over white, the page under a slide,
    and a see-through foreground over the background.  Raises ValueError
    when either is not an accepted colour.
    """
    f, b = parse(fg), parse(bg)
    if f is None or b is None:
        raise ValueError(f"Not a colour: {fg if f is None else bg!r}")
    under = _over(b, (255, 255, 255))
    l1, l2 = _luminance(_over(f, under)), _luminance(under)
    lighter, darker = max(l1, l2), min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)
