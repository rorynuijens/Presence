"""
utils.py — Small shared helpers with no domain-specific dependencies.
"""

import base64
import logging
import os
from functools import lru_cache
from urllib.parse import urlparse
from pathlib import Path
from typing import IO

log = logging.getLogger(__name__)


def safe_subpath(base: Path, untrusted: str) -> "Path | None":
    """
    Resolve *untrusted* relative to *base* and return the Path only if it
    stays within *base*.  Returns None if the resolved path escapes *base*,
    preventing path-traversal via frontmatter (e.g. logo: ../../../etc/passwd).
    Absolute paths in *untrusted* are always rejected.
    """
    if Path(untrusted).is_absolute():
        log.warning("Frontmatter path '%s' is absolute — ignored", untrusted)
        return None
    try:
        candidate = (base / untrusted).resolve()
        base_resolved = base.resolve()
        if candidate == base_resolved or candidate.is_relative_to(base_resolved):
            return candidate
    except Exception:
        pass
    log.warning("Frontmatter path '%s' escapes document directory — ignored", untrusted)
    return None


# Supported logo MIME types; unknown extensions are rejected rather than
# silently mis-labelled as image/png.
_MIME_MAP: dict[str, str] = {
    ".png":  "image/png",
    ".jpg":  "image/jpeg",
    ".jpeg": "image/jpeg",
    ".svg":  "image/svg+xml",
}

# Maximum logo file size (5 MB).  Prevents memory exhaustion when a
# frontmatter logo path points at a large file (e.g. a video file with a
# .png extension, or /dev/urandom on a system with a permissive /dev).
_MAX_LOGO_BYTES = 5 * 1024 * 1024


def encode_logo(logo_path: Path) -> str | None:
    """
    Read *logo_path* and return a base64 data-URI string suitable for
    embedding directly in HTML/CSS.

    Returns None if the file does not exist, has an unsupported extension,
    or exceeds the 5 MB size limit.
    """
    if not logo_path or not logo_path.exists():
        return None

    mime = _MIME_MAP.get(logo_path.suffix.lower())
    if mime is None:
        log.warning(
            "Unsupported logo format '%s'. Supported: %s",
            logo_path.suffix, list(_MIME_MAP),
        )
        return None

    # Check size before reading to avoid allocating a huge buffer.
    try:
        size = logo_path.stat().st_size
    except OSError:
        return None
    if size > _MAX_LOGO_BYTES:
        log.warning(
            "Logo file too large (%d KB > %d KB limit): %s",
            size // 1024, _MAX_LOGO_BYTES // 1024, logo_path,
        )
        return None

    data = base64.b64encode(logo_path.read_bytes()).decode()
    return f"data:{mime};base64,{data}"


def logo_img_tag(logo_b64: str | None) -> str:
    """Return an <img> tag for the logo, or an empty string if no logo."""
    if not logo_b64:
        return ""
    return f'<img class="slide-logo" src="{logo_b64}" alt="logo">'


def progress_bar_html(current: int, total: int) -> str:
    """
    Return a progress bar HTML fragment for slide *current* of *total*.

    How far along the deck is, is a measurement; how the bar draws it is the
    stylesheet's, which reads --p-progress. Setting `width` here instead would
    have put the bar out of a theme's reach.
    """
    pct = int(current / total * 100) if total else 0
    return (
        f'<div class="progress-bar-track">'
        f'<div class="progress-bar-fill" style="--p-progress:{pct}%"></div>'
        f'</div>'
    )


def timestamp() -> str:
    """Return the current local time as HH:MM:SS (used in watch-mode output)."""
    from datetime import datetime
    return datetime.now().strftime("%H:%M:%S")


def compute_slide_start_lines(text: str) -> "list[int | None]":
    """
    The 0-based line in *text* where each slide's content begins.

    Lines are counted over the whole document, frontmatter included, so the
    numbers can be handed straight to the editor.
    """
    from ..model import parse_deck
    return parse_deck(text).start_lines


# ── Intrinsic image size ──────────────────────────────────────────────────────

def image_is_missing(src: str, base_url: "str | None") -> bool:
    """
    True when *src* names a local file that is not there to be drawn.

    Worth asking separately from :func:`image_aspect`, which answers None for
    a missing file and for a perfectly good remote one alike.  Placement is
    automatic, so a picture that fails to load leaves a gap the layout put
    there on purpose-looking terms: the writer cannot tell a low heading from
    a broken path by looking at the slide, and has to be told.

    Remote and inline sources are never reported — a URL is not this
    function's to resolve, and a data: URI carries its own bytes.
    """
    if not src or src.startswith("data:"):
        return False
    parsed = urlparse(src)
    if parsed.scheme in ("http", "https"):
        return False
    try:
        path = Path(src) if Path(src).is_absolute() else (
            (Path(base_url) / src).resolve() if base_url else Path(src)
        )
        return not path.is_file()
    except OSError:
        return True


# The picture formats Presence lets Pillow read. Pillow picks a reader from a
# file's first bytes, not its name, and some readers hand the file to another
# program: EPS and PostScript go to Ghostscript, which runs the file as a
# program. A deck from someone else can hold any bytes under a .png name, so
# Pillow is only ever asked to read these. SVG is not here because Pillow
# never sees it; WeasyPrint draws SVG itself.
PICTURE_FORMATS = ("PNG", "JPEG", "GIF", "WEBP", "BMP", "TIFF")


def open_picture(path: str | os.PathLike | IO[bytes]):
    """
    Open *path*, or an open file, with Pillow, as one of :data:`PICTURE_FORMATS` only.

    Raises what ``Image.open`` raises, including ``UnidentifiedImageError``
    for a file in any other format, whatever its name says.
    """
    from PIL import Image
    return Image.open(path, formats=PICTURE_FORMATS)


@lru_cache(maxsize=512)
def _size_for(path: str, mtime: float, nbytes: int) -> "tuple[int, int] | None":
    """Cached header read. Keyed on mtime and size so edits are picked up."""
    try:
        with open_picture(path) as img:
            return img.size
    except Exception:
        return None


def image_aspect(src: str, base_url: "str | None") -> "float | None":
    """
    Width / height of *src*, or None when it cannot be determined.

    Pillow reads only the header for .size, and the answer is kept against
    the file's modification time and size.  The live render asks on every
    pause in typing, so the file is looked at once (one stat) and opened
    only when it has changed.  The path is not resolved first: stat()
    follows links itself, and resolving would look at every folder above.
    """
    if not src or src.startswith("data:"):
        return None
    parsed = urlparse(src)
    if parsed.scheme in ("http", "https"):
        return None      # not worth a network round trip mid-render
    try:
        path = Path(src) if Path(src).is_absolute() else (
            Path(base_url) / src if base_url else Path(src)
        )
        stat = path.stat()
        size = _size_for(str(path), stat.st_mtime, stat.st_size)
    except OSError:
        return None
    if not size or size[1] == 0:
        return None
    return size[0] / size[1]
