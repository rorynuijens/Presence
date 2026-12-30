"""
convert.py — Top-level orchestration for a single conversion pass.

All error conditions raise exceptions rather than calling sys.exit() so that
this module is safe to call from a background thread or library context.
"""

import logging
from pathlib import Path

log = logging.getLogger(__name__)

from .theme_loader   import theme_roots
from .sources        import SourcePolicy, wants_remote_images
from .web            import EVERY_SITE
from .files          import read_text, write_file
from .build          import build_deck
from .thumbnails     import build_thumbnail_index
from .diagnostics    import build_warnings, encoding_warning
from .worker         import Worker
from .render_context import (DEFAULT_RATIO, DEFAULT_THEME, AppDefaults,
                             RenderContexts)


def convert(
    input_path:  Path,
    output_path: Path,
    theme_name:  str | None,
    ratio:       str | None,
    logo_path:   Path | None,
    thumbnails:  bool,
    theme_dir:   Path | None = None,
    remote_images: bool = False,
) -> None:
    """
    Convert *input_path* (Markdown) to *output_path* (PDF).

    *theme_name*, *ratio* and *logo_path* are what the caller asked for; None
    means it asked for nothing, and the deck's frontmatter decides, then the
    defaults (``light``, ``16:9``, no logo).  A value that was asked for wins
    over the frontmatter, whatever it is.

    *remote_images* allows a deck that asks for pictures from the web to have
    them, from any site.

    Raises ValueError for a deck without slides or a file that is not text,
    ImportError for missing dependencies, and OSError for I/O failures.
    """
    # Imported here: presence.model is built from this package's modules,
    # and this package loads convert() as it starts.
    from ..model import parse_deck

    raw_text, stored = read_text(input_path, piped=True)
    if stored.guessed:
        log.warning("%s", encoding_warning(input_path.name))

    # ── 1. The document, read ─────────────────────────────────────────────────
    deck = parse_deck(raw_text)
    meta = deck.meta

    # ── 2. Theme, ratio, logo and stylesheet ──────────────────────────────────
    # Worked out where the window does it.  What was asked for is taken out of
    # the deck's settings, so that it wins.
    asked = {"theme": theme_name, "ratio": ratio, "logo": logo_path}
    look = RenderContexts(theme_dir).resolve(
        {key: value for key, value in meta.items() if asked.get(key) is None},
        input_path.parent,
        AppDefaults(theme_name or DEFAULT_THEME, ratio or DEFAULT_RATIO, logo_path))

    # ── 3. Slides ─────────────────────────────────────────────────────────
    log.info("Found %d slide(s)", len(deck))
    if deck.skipped:
        log.info("Skipping %d of them", len(deck.skipped))
    if deck.first_is_title:
        log.info("Slide 1 detected as title slide")

    # What this deck may read: its own folder, the theme folders, and the web
    # only if it asks and the caller allows it.  The same rules the window uses.
    sources = SourcePolicy(input_path.parent,
                           extra_roots=theme_roots(theme_dir),
                           deck_asks=wants_remote_images(meta),
                           sites=EVERY_SITE if remote_images else frozenset())

    with Worker() as worker:
        built = build_deck(deck, look, sources, str(input_path.parent),
                           worker=worker)
    slide_info = built.slide_info

    # ── 4. Write PDF ───────────────────────────────────────────────────────
    # Only the PDF is written.  Nothing else goes next to it, because a
    # file there with the same name belongs to the writer.
    write_file(output_path, built.pdf)
    log.info("PDF written: %s", output_path)

    # Nothing here stops a deck being produced, and none of it is
    # visible in the slides themselves, so it has to be said out loud.
    for warning in build_warnings(slide_info, look.warnings,
                                  deck.settings_problem):
        log.warning("%s", warning)

    # ── 5. Thumbnail index ─────────────────────────────────────────────────
    if thumbnails:
        index_path = build_thumbnail_index(
            [info for info in slide_info if not info.get("skipped")], output_path, look.theme, meta
        )
        log.info("Thumbnail index: %s", index_path)
