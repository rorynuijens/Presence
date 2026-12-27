"""
image_effects.py — A picture's colour treatment, baked into its pixels.

WeasyPrint drops CSS ``filter`` and every blend mode at parse time — measured
against 70.0, and recorded in THEME-CONTRACT.md — so there is no stylesheet
answer to greyscale, sepia, blur or a tint.  The file is re-encoded with
Pillow instead.  Tint is a blend done here for the same reason, and because
washing a colour over a picture is one operation whether the picture is
alone, one of a pair, or a cell in a gallery.

A picture is made as small as the slide can use before it is treated.  A
camera's own size only costs time and memory, and all of it ends up in the
PDF.
"""

import base64
import threading
from collections import OrderedDict
from collections.abc import Callable
from io import BytesIO
from pathlib import Path
from urllib.parse import urlparse

from . import colours
from .utils import open_picture, upright, upright_size

_PIXEL_FILTERS = ("bw", "greyscale", "sepia", "blur", "lighten", "darken")

# What each named filter does, in the amount the name implies. A writer picks
# an effect, not a number — the one exception is blur, whose right strength
# depends on the picture, and which therefore carries its own token argument.
_SEPIA_DARK  = "#2b1a08"
_SEPIA_LIGHT = "#ffe8c0"
_BRIGHTEN    = 1.35
_DARKEN      = 0.62
_TINT_BLEND  = 0.38

#: How much of what was treated is kept, for the next render of the slide.
KEPT_BYTES = 64 * 1024 ** 2


class _Kept:
    """
    Treated pictures, up to a number of bytes; the least used go first.

    A build and the live render ask at the same time, from their own threads.
    """

    def __init__(self, limit: int) -> None:
        self.limit = limit
        self.size  = 0
        self._items: OrderedDict[tuple, str | None] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: tuple, make: Callable[[], str | None]) -> str | None:
        with self._lock:
            if key in self._items:
                self._items.move_to_end(key)
                return self._items[key]
        made = make()                   # slow, so not while holding the lock
        with self._lock:
            if key not in self._items:
                self._items[key] = made
                self.size += len(made or "")
            while self.size > self.limit:
                _key, dropped = self._items.popitem(last=False)
                self.size -= len(dropped or "")
        return made

    def clear(self) -> None:
        with self._lock:
            self._items.clear()
            self.size = 0


_kept = _Kept(KEPT_BYTES)


def _treatment_key(layout: dict) -> tuple:
    """
    The part of *layout* that changes the picture's pixels, as a cache key.

    Placement, fit and opacity are not in here: those are the stylesheet's to
    apply and a theme's to argue with, so the same file baked once serves
    every arrangement it appears in.
    """
    filt = layout.get("filter")
    return (filt if filt in _PIXEL_FILTERS else None,
            int(layout.get("blur", 0) or 0),
            layout.get("tint") or None)


def apply_img_effects(src: str, base_url: str | None, layout: dict,
                      box: tuple[int, int] | None = None) -> str:
    """
    Bake this picture's colour treatment into its pixels; return a data URI.

    A picture larger than it takes to cover *box* is made that size first.

    Falls back to *src* unchanged when there is nothing to do, when Pillow is
    missing, when the file cannot be opened, or when the source is remote or
    already inline — a network round trip mid-render is not worth a filter,
    and a data URI carries bytes this cannot second-guess.

    This is the only place a treatment becomes visible, so it is also the
    only place that needs to know a filter is exclusive: one named effect,
    optionally tinted, per picture.
    """
    key = filt, blur, tint = _treatment_key(layout)
    if key == (None, 0, None):
        return src
    if src.startswith("data:"):
        return src

    parsed = urlparse(src)
    if parsed.scheme in ("http", "https"):
        return src

    try:
        if parsed.scheme == "file":
            img_path = Path(parsed.path)
        elif Path(src).is_absolute():
            img_path = Path(src)
        elif base_url:
            img_path = (Path(base_url) / src).resolve()
        else:
            img_path = Path(src)
        stat = img_path.stat()
    except OSError:
        return src

    # Keyed on the file's mtime and size as well as its name, so editing a
    # picture in place is picked up, and on the treatment, so the live render
    # — which draws the slide under the cursor on every pause in typing —
    # treats a photograph once rather than once a keystroke.
    path = str(img_path)
    return _kept.get((path, stat.st_mtime, stat.st_size, box, *key),
                     lambda: _baked(path, filt, blur, tint, box)) or src


def _rgb_profile(img) -> bytes | None:
    """
    What *img* says its colours mean, for the picture made from it.

    Only a profile for RGB, because that is what the picture becomes: one for
    a printer's inks or for greys would be wrong about it.
    """
    profile = img.info.get("icc_profile")
    return profile if profile and profile[16:20] == b"RGB " else None


def _baked(path: str, filt: str | None, blur: int, tint: str | None,
           box: tuple[int, int] | None = None) -> str | None:
    """The picture at *path*, treated, as a data URI; None if it cannot be."""
    try:
        from PIL import Image, ImageEnhance, ImageFilter, ImageOps
    except ImportError:
        return None

    try:
        img = open_picture(path)
        width, height = upright_size(img)
        scale = min(1.0, max(box[0] / width, box[1] / height)) if box else 1.0
        if scale < 1:
            # A JPEG can be read at a fraction of its size to begin with.
            img.draft(img.mode, (round(img.width * scale), round(img.height * scale)))
        # The note saying which way up it goes is lost below, so it is
        # turned now, as WeasyPrint turns an untreated one.
        img = upright(img)
        profile = _rgb_profile(img)
        # A PNG can also name one colour, or some of its palette, as clear.
        has_alpha = (img.mode in ("RGBA", "LA", "PA")
                     or "transparency" in img.info)
        if img.mode.startswith("I"):
            # 16 bits a pixel, which convert() cuts off at white.
            img = img.convert("I").point(lambda v: v * (1 / 256)).convert("L")
            has_alpha = False
        img = img.convert("RGBA" if has_alpha else "RGB")
        if scale < 1:
            img = img.resize((max(1, round(width * scale)),
                              max(1, round(height * scale))), reducing_gap=3.0)

        # Alpha does not survive the grade operations below, so it is set
        # aside and put back afterwards rather than being flattened onto a
        # background this function cannot know the colour of.
        alpha = img.getchannel("A") if has_alpha else None
        rgb   = img.convert("RGB")

        if filt == "greyscale":
            rgb = ImageOps.grayscale(rgb).convert("RGB")
        elif filt == "bw":
            rgb = (ImageOps.grayscale(rgb)
                   .point([0] * 128 + [255] * 128)
                   .convert("RGB"))
        elif filt == "sepia":
            rgb = ImageOps.colorize(ImageOps.grayscale(rgb),
                                    _SEPIA_DARK, _SEPIA_LIGHT).convert("RGB")
        elif filt == "lighten":
            rgb = ImageEnhance.Brightness(rgb).enhance(_BRIGHTEN)
        elif filt == "darken":
            rgb = ImageEnhance.Brightness(rgb).enhance(_DARKEN)
        elif filt == "blur" and blur > 0:
            rgb = rgb.filter(ImageFilter.GaussianBlur(radius=blur * scale))

        tint_rgba = colours.parse(tint) if tint else None
        if tint_rgba is not None:    # a word that is not a colour tints nothing
            wash = Image.new("RGB", rgb.size, tuple(tint_rgba[:3]))
            rgb = Image.blend(rgb, wash, _TINT_BLEND)

        if alpha is not None:
            rgb = rgb.convert("RGBA")
            rgb.putalpha(alpha)

        buf = BytesIO()
        fmt = "PNG" if alpha is not None else "JPEG"
        save_kw = {} if fmt == "PNG" else {"quality": 85, "optimize": True}
        if profile:
            save_kw["icc_profile"] = profile
        rgb.save(buf, format=fmt, **save_kw)
        b64 = base64.b64encode(buf.getvalue()).decode()
        mime = "image/png" if fmt == "PNG" else "image/jpeg"
        return f"data:{mime};base64,{b64}"

    except Exception:
        return None
