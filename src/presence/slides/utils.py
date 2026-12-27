"""
utils.py — Small shared helpers with no domain-specific dependencies.
"""

import base64
import io
import logging
import os
import warnings
from functools import lru_cache
from urllib.parse import unquote, urlparse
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


# The files a slide or a logo can show, and what each is.  The only such list:
# the file choosers, what can be dropped and the logo all read it.
PICTURE_TYPES: dict[str, str] = {
    ".png":  "image/png",
    ".jpg":  "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif":  "image/gif",
    ".webp": "image/webp",
    ".svg":  "image/svg+xml",
    ".bmp":  "image/bmp",
    ".tiff": "image/tiff",
    ".tif":  "image/tiff",
}
#: The same list, to say to somebody.
PICTURE_NAMES = "PNG, JPEG, GIF, WebP, SVG, BMP or TIFF"

# Maximum logo file size (5 MB).  Prevents memory exhaustion when a
# frontmatter logo path points at a large file (e.g. a video file with a
# .png extension, or /dev/urandom on a system with a permissive /dev).
_MAX_LOGO_BYTES = 5 * 1024 * 1024


def encode_logo(logo_path: Path) -> str | None:
    """
    Read *logo_path* and return a base64 data-URI string suitable for
    embedding directly in HTML/CSS.

    Returns None if the file does not exist, is not one of
    :data:`PICTURE_TYPES`, or is too large, as a file or once unpacked.
    """
    if not logo_path or not logo_path.exists():
        return None

    mime = PICTURE_TYPES.get(logo_path.suffix.lower())
    if mime is None:
        log.warning(
            "Unsupported logo format '%s'. Supported: %s",
            logo_path.suffix, PICTURE_NAMES,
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

    body = logo_path.read_bytes()
    if bytes_too_large(body):
        log.warning("Logo has too many pixels: %s", logo_path)
        return None
    data = base64.b64encode(body).decode()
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


def as_a_file_name(address: str) -> str | None:
    """
    *address* with ``%20`` read as a space, and the like.

    That is how other Markdown editors write such a name.  None when it comes
    to the same thing, or to something no file can be called.
    """
    if "%" not in address:
        return None
    name = unquote(address)
    return None if name == address or "\0" in name else name


# ── Opening a picture ─────────────────────────────────────────────────────────

# The picture formats Presence lets Pillow read. Pillow picks a reader from a
# file's first bytes, not its name, and some readers hand the file to another
# program: EPS and PostScript go to Ghostscript, which runs the file as a
# program. A deck from someone else can hold any bytes under a .png name, so
# Pillow is only ever asked to read these. SVG is not here because Pillow
# never sees it; WeasyPrint draws SVG itself.
PICTURE_FORMATS = ("PNG", "JPEG", "GIF", "WEBP", "BMP", "TIFF")

#: The most pixels a picture may have.  Each takes 4 bytes once unpacked, so
#: this is 300 MB, whatever the file's own size: 20 KB can hold 169 million.
#: The largest cameras in common use have 61 million.
MAX_PIXELS = 75_000_000


def limit_pictures() -> None:
    """
    Have Pillow refuse a picture of more than :data:`MAX_PIXELS`.

    For the whole process, because WeasyPrint opens pictures itself.  Pillow
    refuses above twice its own number and warns above it; the warning is
    about pictures that are fine here.
    """
    from PIL import Image
    if Image.MAX_IMAGE_PIXELS != MAX_PIXELS // 2:
        Image.MAX_IMAGE_PIXELS = MAX_PIXELS // 2
        warnings.filterwarnings("ignore", category=Image.DecompressionBombWarning)


def open_picture(path: str | os.PathLike | IO[bytes]):
    """
    Open *path*, or an open file, with Pillow, as one of :data:`PICTURE_FORMATS` only.

    Raises what ``Image.open`` raises, including ``UnidentifiedImageError``
    for a file in any other format, whatever its name says, and
    ``DecompressionBombError`` for one of more than :data:`MAX_PIXELS`.
    """
    from PIL import Image
    limit_pictures()
    return Image.open(path, formats=PICTURE_FORMATS)


def _is_turned(img) -> bool:
    """Whether the camera was held on its side, so width and height swap."""
    # Asked only of a picture that has the note: Pillow would unpack any other
    # to look for it.  WeasyPrint goes by the same.
    return "exif" in img.info and img.getexif().get(0x0112, 1) >= 5


def upright_size(img) -> tuple[int, int]:
    """The size of *img* the way it is shown, from its header alone."""
    width, height = img.size
    return (height, width) if _is_turned(img) else (width, height)


def upright(img):
    """*img* turned the way the camera was held, as WeasyPrint shows it."""
    from PIL import ImageOps
    return ImageOps.exif_transpose(img) if "exif" in img.info else img


# ── What a file's header says ─────────────────────────────────────────────────

_TOO_LARGE = (0, 0)


@lru_cache(maxsize=512)
def _header(path: str, mtime: float, nbytes: int) -> "tuple[int, int] | None":
    """
    The size of a picture as it is shown, ``_TOO_LARGE``, or None.

    Cached.  Keyed on mtime and size so edits are picked up.
    """
    return _size_in(path)


def _size_in(file: "str | IO[bytes]") -> "tuple[int, int] | None":
    from PIL import Image
    try:
        with open_picture(file) as img:
            return upright_size(img)
    except Image.DecompressionBombError:
        return _TOO_LARGE
    except Exception:
        return None


def bytes_too_large(body: bytes) -> bool:
    """Whether the picture *body* is has more than :data:`MAX_PIXELS`."""
    return _size_in(io.BytesIO(body)) == _TOO_LARGE


def picture_too_large(picture: Path, stat: os.stat_result) -> bool:
    """The same for the file *picture*, whose state is *stat*."""
    return _header(str(picture), stat.st_mtime, stat.st_size) == _TOO_LARGE


def picture_damaged(picture: Path, stat: os.stat_result) -> bool:
    """
    Whether part of the file *picture*, whose state is *stat*, is missing.

    WeasyPrint copies a PNG or JPEG into the PDF as it is, so one that was cut
    off comes out half black or half empty.
    """
    return _damaged(str(picture), stat.st_mtime, stat.st_size)


@lru_cache(maxsize=512)
def _damaged(path: str, mtime: float, nbytes: int) -> bool:
    try:
        with open_picture(path) as img:
            if img.format == "PNG":
                img.verify()            # adds up each part, unpacks nothing
            elif img.format in ("JPEG", "MPO"):
                return _jpeg_cut_off(Path(path).read_bytes())
    except (SyntaxError, OSError, ValueError):
        # Not a picture Pillow reads: an SVG, or one WeasyPrint reports.
        return isinstance(_header(path, mtime, nbytes), tuple)
    return False


def _jpeg_cut_off(data: bytes) -> bool:
    """
    Whether a JPEG stops before the mark that ends it.

    A camera's preview, inside the file's head, ends with the same mark, so
    the head is stepped over.  Nothing in the picture itself can look like it.
    """
    at = 2
    while at + 4 <= len(data) and data[at] == 0xFF:
        if data[at + 1] == 0xDA:        # the picture itself starts here
            return data.find(b"\xff\xd9", at) < 0
        if data[at + 1] == 0xFF:        # padding
            at += 1
            continue
        at += 2 + int.from_bytes(data[at + 2:at + 4], "big")
    return at + 4 > len(data)


def image_aspect(src: str, base_url: "str | None") -> "float | None":
    """
    Width / height of *src* as shown, or None when it cannot be determined.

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
        size = _header(str(path), stat.st_mtime, stat.st_size)
    except OSError:
        return None
    if not size or size[1] == 0:
        return None
    return size[0] / size[1]
