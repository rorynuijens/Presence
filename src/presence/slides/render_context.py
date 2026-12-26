"""
render_context.py — What a deck renders with: its theme, size and stylesheet.

The one place that works this out, for the window and the command line, so
the two cannot disagree.  The deck's own settings come first and the caller's
fill the gaps.  A setting that cannot be used is a typo, not a reason to
refuse the deck: something else takes its place, and ``warnings`` says so.

The answer is kept until anything it was made from changes, so a keystroke
does not re-read fonts and re-run Pygments.
"""

from __future__ import annotations

import dataclasses
import os
import tempfile
import threading
from pathlib import Path

from .css import build_css
from .diagnostics import (logo_warning, ratio_warning, stylesheet_warning,
                          theme_warning)
from .files import NotTextError, read_text
from .theme_loader import (file_state, load_all_themes, theme_fingerprint,
                           with_deck_theme)
from .themes import ASPECT_RATIOS, Theme
from .utils import encode_logo, safe_subpath

DEFAULT_THEME = "light"
DEFAULT_RATIO = "16:9"


@dataclasses.dataclass(frozen=True)
class RenderContext:
    """Everything needed to turn slide Markdown into HTML, minus the Markdown."""
    css:      str
    width:    int
    height:   int
    logo_b64: str | None
    theme:    Theme
    #: One sentence for every setting that could not be used as written.
    warnings: tuple[str, ...] = ()


@dataclasses.dataclass(frozen=True)
class AppDefaults:
    """What a deck that does not name one gets."""
    theme:      str         = DEFAULT_THEME
    ratio:      str         = DEFAULT_RATIO
    logo_path:  Path | None = None
    #: How tall the logo is drawn, as a multiple of the theme's height for it.
    logo_scale: float       = 1.0


class RenderContexts:
    """
    Resolves render contexts, and remembers the last one.

    *theme_dir* is one more folder to look for themes in.
    """

    def __init__(self, theme_dir: Path | None = None) -> None:
        self._theme_dir = theme_dir
        self._lock = threading.Lock()
        self._key:   tuple | None         = None
        self._value: RenderContext | None = None

    def forget(self) -> None:
        with self._lock:
            self._key = self._value = None

    def state(self, meta: dict, base_dir: Path | None, app: AppDefaults) -> tuple:
        """
        What :meth:`resolve` would work from, without the work.

        It differs from an earlier answer when the deck would look different:
        another setting, or a theme, logo or stylesheet changed on disk.
        """
        return self._look_up(meta, base_dir, app)[0]

    def _look_up(self, meta: dict, base_dir: Path | None, app: AppDefaults):
        """That state, and what it is the state of."""
        warnings: list[str] = []
        theme     = self._theme(meta, base_dir, app, warnings)
        ratio     = _ratio(meta, app, warnings)
        logo_path = _logo_path(meta, base_dir, app.logo_path)
        extra_css = _extra_css(meta, base_dir, warnings)

        # Keyed on what the files hold, not only on their names, so a theme,
        # logo or stylesheet edited on disk is picked up on the next render.
        key = (tuple(warnings), ratio, theme.slug, theme.source_dir,
               theme_fingerprint(theme), meta.get("logo"),
               str(logo_path) if logo_path else None,
               file_state(logo_path) if logo_path else (),
               app.logo_scale,
               str(extra_css) if extra_css else None,
               file_state(extra_css) if extra_css else (),
               str(base_dir))
        return key, warnings, theme, ratio, logo_path, extra_css

    def resolve(self, meta: dict, base_dir: Path | None,
                app: AppDefaults) -> RenderContext:
        """
        The theme, geometry, logo and stylesheet for a deck.

        *meta* is its settings and *base_dir* its folder, or None for a draft
        that was never saved.
        """
        key, warnings, theme, ratio, logo_path, extra_css = self._look_up(
            meta, base_dir, app)
        with self._lock:
            if self._key == key and self._value is not None:
                return self._value

        width, height = ASPECT_RATIOS[ratio]
        logo_b64 = encode_logo(logo_path) if logo_path else None
        named = meta.get("logo")
        if logo_b64 is None and (named or logo_path is not None):
            # A draft has no folder yet, so its logo cannot be there either.
            if not (named and base_dir is None):
                warnings.append(logo_warning(named or str(logo_path), bool(named)))
        context = RenderContext(
            css=_stylesheet(theme, extra_css, width, height, logo_b64,
                            app.logo_scale, warnings),
            width=width, height=height,
            logo_b64=logo_b64,
            theme=theme,
            warnings=tuple(warnings),
        )
        with self._lock:
            self._key, self._value = key, context
        return context

    def _theme(self, meta: dict, base_dir: Path | None, app: AppDefaults,
               warnings: list[str]) -> Theme:
        """
        The theme the deck names, or the nearest thing that is installed: the
        caller's default, then Light, then any.
        """
        themes = with_deck_theme(load_all_themes(extra_dir=self._theme_dir),
                                 base_dir)
        wanted = meta.get("theme") or app.theme
        if wanted in themes:
            return themes[wanted]
        if not themes:
            raise ValueError(
                f"Theme '{wanted}' not found and no themes are installed.")
        used = next((name for name in (app.theme, DEFAULT_THEME) if name in themes),
                    min(themes))
        warnings.append(theme_warning(wanted, themes[used].name))
        return themes[used]


def deck_ratio(meta: dict, app_ratio: str) -> str:
    """The ratio a deck is drawn at: its own, the app's, or 16:9."""
    return next((ratio for ratio in (meta.get("ratio"), app_ratio)
                 if ratio in ASPECT_RATIOS), DEFAULT_RATIO)


def _ratio(meta: dict, app: AppDefaults, warnings: list[str]) -> str:
    wanted = meta.get("ratio") or app.ratio
    used = deck_ratio(meta, app.ratio)
    if wanted != used:
        warnings.append(ratio_warning(wanted, used, list(ASPECT_RATIOS)))
    return used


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
    return safe_subpath(base_dir, meta["logo"])


def _extra_css(meta: dict, base_dir: Path | None,
               warnings: list[str]) -> Path | None:
    """The deck's own stylesheet, if it is a file in the deck's folder."""
    name = meta.get("custom_css")
    if not name or base_dir is None:
        return None
    path = safe_subpath(base_dir, name)
    if path is None or not path.is_file():
        warnings.append(stylesheet_warning(name))
        return None
    return path


def _stylesheet(theme: Theme, extra_css: Path | None, width: int, height: int,
                logo_b64: str | None, logo_scale: float,
                warnings: list[str]) -> str:
    """The deck's stylesheet, with its own ``custom_css`` after the theme's."""
    if extra_css is None:
        return build_css(theme, width, height, logo_b64, logo_scale=logo_scale)
    try:
        combined = read_text(extra_css)[0]
    except (OSError, NotTextError):
        warnings.append(stylesheet_warning(extra_css.name))
        return build_css(theme, width, height, logo_b64, logo_scale=logo_scale)
    if theme.custom_css_path:
        combined = (Path(theme.custom_css_path).read_text(encoding="utf-8")
                    + "\n\n/* Presentation override */\n" + combined)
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
