"""
render_context.py — What a deck renders with: its theme, size and stylesheet.

The deck's own settings come first and the app's fill the gaps.  The answer
is kept until anything it was made from changes, so a keystroke does not
re-read fonts and re-run Pygments.
"""

from __future__ import annotations

import dataclasses
import os
import tempfile
import threading
from pathlib import Path

from .slides.css import build_css
from .slides.theme_loader import (file_state, load_all_themes,
                                  theme_fingerprint, with_deck_theme)
from .slides.themes import ASPECT_RATIOS, Theme
from .slides.utils import encode_logo, safe_subpath


@dataclasses.dataclass(frozen=True)
class RenderContext:
    """Everything needed to turn slide Markdown into HTML, minus the Markdown."""
    css:      str
    width:    int
    height:   int
    logo_b64: str | None
    # Set when the theme the document asked for was not installed, so the
    # build can say which palette it actually used.  Cached with the rest of
    # the context, which is right: the same document gets the same answer.
    theme_warning: str | None = None


@dataclasses.dataclass(frozen=True)
class AppDefaults:
    """The app's own settings, for a deck that does not name one."""
    theme:      str
    ratio:      str
    logo_path:  Path | None
    #: How tall the logo is drawn, as a multiple of the theme's height for it.
    logo_scale: float


class RenderContexts:
    """Resolves render contexts, and remembers the last one."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._key:   tuple | None         = None
        self._value: RenderContext | None = None

    def forget(self) -> None:
        with self._lock:
            self._key = self._value = None

    def resolve(self, meta: dict, base_dir: Path | None,
                app: AppDefaults) -> RenderContext:
        """
        The theme, geometry, logo and stylesheet for a deck.

        *meta* is its settings and *base_dir* its folder, or None for a draft
        that was never saved.
        """
        ratio     = meta.get("ratio", app.ratio)
        logo_path = _logo_path(meta, base_dir, app.logo_path)
        extra_css = None
        if meta.get("custom_css") and base_dir is not None:
            extra_css = safe_subpath(base_dir, meta["custom_css"])
        theme, warning = _theme(meta.get("theme", app.theme), base_dir, app.theme)

        # Keyed on what the files hold, not only on their names, so a theme,
        # logo or stylesheet edited on disk is picked up on the next render.
        key = (warning, ratio, theme.slug, theme.source_dir,
               theme_fingerprint(theme),
               str(logo_path) if logo_path else None,
               file_state(logo_path) if logo_path else (),
               app.logo_scale,
               str(extra_css) if extra_css else None,
               file_state(extra_css) if extra_css else (),
               str(base_dir))
        with self._lock:
            if self._key == key and self._value is not None:
                return self._value

        width, height = ASPECT_RATIOS.get(ratio, ASPECT_RATIOS["16:9"])
        logo_b64 = encode_logo(logo_path) if logo_path else None
        context = RenderContext(
            css=_stylesheet(theme, extra_css, width, height, logo_b64,
                            app.logo_scale),
            width=width, height=height,
            logo_b64=logo_b64,
            theme_warning=warning,
        )
        with self._lock:
            self._key, self._value = key, context
        return context


def _logo_path(meta: dict, base_dir: Path | None,
               app_logo: Path | None) -> Path | None:
    """
    The logo a deck shows.

    A deck that names its logo decides, as it does its theme and ratio; an
    empty ``logo:`` means none.  The app's own logo is for decks that say
    nothing.  Read only from the deck's own folder, so an untrusted .md file
    cannot exfiltrate arbitrary files.
    """
    if "logo" not in meta:
        return app_logo
    if not meta["logo"] or base_dir is None:
        return None
    return safe_subpath(base_dir, str(meta["logo"])) or None


def _theme(name: str, base_dir: Path | None,
           app_theme: str) -> tuple[Theme, str | None]:
    """
    The theme called *name*, and what to say when it is not installed.

    A name that is not installed is a typo, not a reason to refuse to render
    — but the deck comes back in a palette the writer did not choose, which
    looks like nothing went wrong at all.  So it falls back to the app's own
    default, then to whatever is installed, and says so either way.
    """
    themes = with_deck_theme(load_all_themes(), base_dir)
    if name in themes:
        return themes[name], None
    theme = themes.get(app_theme) or next(iter(themes.values()), None)
    if theme is None:
        raise ValueError(
            f"Theme '{name}' not found and no themes are installed.")
    return theme, f"Theme '{name}' is not installed — using {theme.name}."


def _stylesheet(theme: Theme, extra_css: Path | None, width: int, height: int,
                logo_b64: str | None, logo_scale: float) -> str:
    """The deck's stylesheet, with its own ``custom_css`` after the theme's."""
    if extra_css is None or not extra_css.exists():
        return build_css(theme, width, height, logo_b64, logo_scale=logo_scale)
    if not theme.custom_css_path:
        theme = dataclasses.replace(theme, custom_css_path=str(extra_css))
        return build_css(theme, width, height, logo_b64, logo_scale=logo_scale)

    combined = (Path(theme.custom_css_path).read_text(encoding="utf-8")
                + "\n\n/* Presentation override */\n"
                + extra_css.read_text(encoding="utf-8"))
    fd, name = tempfile.mkstemp(suffix=".css")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as tmp:
            tmp.write(combined)
        # build_css() puts the stylesheet into the string it returns, so the
        # file is not needed once it has.
        theme = dataclasses.replace(theme, custom_css_path=name)
        return build_css(theme, width, height, logo_b64, logo_scale=logo_scale)
    finally:
        try:
            Path(name).unlink(missing_ok=True)
        except OSError:
            pass
