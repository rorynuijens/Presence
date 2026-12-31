"""
form.py — The theme editor's fields without their widgets.

What a new theme starts on, which presets and fonts are offered, what makes
an identifier usable, and what is written to theme.json.
"""

from __future__ import annotations

import dataclasses
import re
from itertools import count

from ..i18n import _
from ..slides.css import read_own_css
from ..slides.theme_loader import load_all_themes, slug_or_mark
from ..slides.themes import Theme

SLUG_RE             = re.compile(r'^[a-z0-9_-]+$')

# WCAG's thresholds for text.  The accent is held to CONTRAST_AA because
# css.py gives it `strong` and `a` at body size, not only headings — which
# is why relaxing it to the large-text bar would have been the wrong way to
# make a failing palette pass.  theme_manager_ui imports CONTRAST_AA rather
# than restating it.
CONTRAST_AA  = 4.5
CONTRAST_AAA = 7.0

CALLOUT_KINDS = ("tip", "info", "warning", "danger")

# Palette presets — each entry is (label, bg, fg, accent, title_bg, title_fg)
#
# Every accent clears 4.5:1 against its background, which is the bar the
# contrast strip holds them to and the one that matters: the accent is not
# only heading colour, it is also `strong` and `a` at body size (css.py).
# Classic and Parchment did not — 3.2:1 and 3.8:1 — so a new theme started
# on a palette the editor then marked as failing.  Both were darkened along
# their own hue by the least that clears the bar.
PRESETS: list[tuple[str, str, str, str, str, str]] = [
    ("Classic",   "#ffffff", "#1a1a2e", "#ba5d00", "#1a1a2e", "#ffffff"),
    ("Midnight",  "#1a1a2e", "#e8e8f0", "#5b8dee", "#0d0d1a", "#ffffff"),
    ("Sage",      "#f5f0e8", "#1c2b1e", "#2d6a4f", "#1c2b1e", "#f5f0e8"),
    ("Carbon",    "#111111", "#f0f0f0", "#ff6b6b", "#000000", "#f0f0f0"),
    ("Parchment", "#fefae0", "#3a2a1a", "#a96121", "#3a2a1a", "#fefae0"),
    ("Arctic",    "#e8f4f8", "#0d2b3e", "#185fa5", "#0d2b3e", "#e8f4f8"),
    ("Violet",    "#f5f0ff", "#1e0a3c", "#7c3aed", "#1e0a3c", "#f5f0ff"),
    ("Dusk",      "#2d1b3d", "#f0e8ff", "#c084fc", "#1a0d2e", "#f0e8ff"),
]

# Font options — (label, body_font CSS stack, sample text)
FONTS: list[tuple[str, str, str]] = [
    (_("System sans"),  "'Liberation Sans', 'Cantarell', Arial, sans-serif",
     _("Clean and readable")),
    ("IBM Plex",     "'IBM Plex Sans', 'Liberation Sans', Arial, sans-serif",
     _("Modern and professional")),
    (_("Serif"),        "'Liberation Serif', Georgia, serif",
     _("Traditional and elegant")),
    (_("Rounded"),      "'Cantarell', 'Liberation Sans', Arial, sans-serif",
     _("Friendly and approachable")),
    (_("Mono"),         "'Fira Code', 'Liberation Mono', monospace",
     _("Technical and precise")),
]


def initial_theme(existing: Theme | None) -> Theme:
    """
    The theme the form opens on.

    A new theme starts on the first preset so the preview has something
    to draw; an existing one is copied verbatim.  Nothing else applies a
    preset — see the class docstring on why the wizard's toggle groups
    overwrote the theme they were asked to edit.
    """
    if existing is None:
        t = Theme(name=_("New Theme"), slug="new-theme", author="")
        _name, bg, fg, accent, title_bg, title_fg = PRESETS[0]
        return dataclasses.replace(
            t, bg=bg, fg=fg, accent=accent,
            title_bg=title_bg, title_fg=title_fg,
        )
    return dataclasses.replace(existing)


def load_custom_css(existing: Theme | None) -> str:
    """
    The stylesheet *existing* came with, or "" when it has none.

    Raises OSError or ValueError when it cannot be read: that is not the same
    as having none, because a theme saved without one loses it.
    """
    if existing is None:
        return ""
    return read_own_css(existing)


def theme_json(t: Theme) -> dict:
    """What theme.json holds for *t*.  Empty optional fields are left out."""
    data: dict = {
        "name":        t.name,
        "slug":        t.slug,
        "author":      t.author,
        "version":     t.version,
        "description": t.description,
        "bg":          t.bg,
        "fg":          t.fg,
        "accent":      t.accent,
    }
    if t.accent2:
        data["accent2"] = t.accent2
    if t.heading_color:
        data["heading_color"] = t.heading_color
    data["code_bg"]  = t.code_bg
    data["title_bg"] = t.title_bg
    data["title_fg"] = t.title_fg
    if t.title_accent:
        data["title_accent"] = t.title_accent
    data["body_font"] = t.body_font
    if t.heading_font:
        data["heading_font"] = t.heading_font
    data["mono_font"]      = t.mono_font
    data["base_size"]      = t.base_size
    data["pygments_style"] = t.pygments_style
    for kind in CALLOUT_KINDS:
        data[f"callout_{kind}"]      = list(getattr(t, f"callout_{kind}"))
        data[f"callout_icon_{kind}"] = getattr(t, f"callout_icon_{kind}")
    return data


def auto_slug(name: str) -> str:
    """An identifier made from a theme's name."""
    return slug_or_mark(
        re.sub(r"[^a-z0-9_]+", "-", name.lower()).strip("-"), name)


def free_slug(name: str) -> str:
    """The same, with a number after it when an installed theme has it."""
    slug, taken = auto_slug(name), load_all_themes()
    if slug not in taken:
        return slug
    return next(numbered for n in count(2)
                if (numbered := f"{slug}-{n}") not in taken)


def copy_of(theme: Theme) -> Theme:
    """*theme* as the start of a new one, to be named and signed again."""
    name = _("{name} (copy)").format(name=theme.name)
    return dataclasses.replace(theme, name=name, slug=free_slug(name), author="")


def slug_problem(slug: str, editing: Theme | None) -> str:
    """
    Why *slug* cannot be used, or "" when it can.

    The theme being edited may keep its own identifier.
    """
    if not slug:
        return _("The identifier cannot be empty")
    if not SLUG_RE.match(slug):
        return _("Only lowercase letters, digits, hyphens, and underscores")
    if slug in load_all_themes() and slug != (editing.slug if editing else None):
        return _("'{slug}' is already used by an installed theme").format(slug=slug)
    return ""
