"""
page_prints.py — Telling whether a page of a PDF looks as it did before.

Drawing the strip's pictures is most of a build, and most builds change one
slide.  So each page gets a print: a short text that is the same for as long
as the page is.  A slide whose print was seen before keeps its picture.

It is taken from the page as WeasyPrint wrote it, and not from the slide's
text: a theme can number, count and colour slides by the ones around them, so
the same text is no promise of the same picture.

What a page draws with (pictures, groups, patterns) is named by counting
through the whole document, so one slide more renames everything after it.  A
print has what the names stand for in their place.
"""
from __future__ import annotations

import hashlib
import logging
import re
from typing import Any

log = logging.getLogger(__name__)

#: A name in a page's drawing, and what is done with it.  A font has its size
#: in between.
_NAMED = re.compile(
    rb"/([^\s/<>\[\]()]+) (?:([\d.-]+) )?(Do|gs|sh|scn|SCN|Tf)\b")
#: Where each of those looks the name up.
_KINDS = {b"Do": "XObject", b"gs": "ExtGState", b"sh": "Shading",
          b"scn": "Pattern", b"SCN": "Pattern"}
_REFERENCE = re.compile(rb"(\d+) 0 R")


def page_prints(document: Any, pdf: Any) -> list[str]:
    """
    The print of every page of *pdf*, which WeasyPrint made of *document*.

    None at all if they cannot be taken, and then every slide is drawn: the
    inside of a PDF is WeasyPrint's and may change between versions.
    """
    try:
        return _Prints(document, pdf).all()
    except Exception:
        log.debug("Could not take the prints of the pages", exc_info=True)
        return []


class _Prints:
    def __init__(self, document: Any, pdf: Any) -> None:
        self._pdf = pdf
        self._known: dict[int, bytes] = {}
        self._fonts = _font_prints(document)

    def all(self) -> list[str]:
        prints = []
        for reference in self._pdf.page_references:
            page = self._object(reference)
            contents = self._object(page["Contents"])
            resources = self._object(page["Resources"])
            prints.append(_digest(
                _data(page["MediaBox"]),
                self._drawing(contents, resources)).decode())
        return prints

    def _object(self, value: Any) -> Any:
        """What *value* refers to, or itself."""
        found = _REFERENCE.fullmatch(value) if isinstance(value, bytes) else None
        return self._pdf.objects[int(found[1])] if found else value

    def _drawing(self, stream: Any, resources: Any) -> bytes:
        """What *stream* draws, with each name replaced by what it means."""
        def meaning(name: re.Match) -> bytes:
            if name[3] == b"Tf":
                means = self._fonts[name[1]]
            else:
                means = self._print_of(
                    resources[_KINDS[name[3]]][name[1].decode()])
            return b" ".join((means, name[2] or b"", name[3]))
        return _NAMED.sub(meaning, b"\n".join(map(_data, stream.stream)))

    def _print_of(self, value: Any) -> bytes:
        thing = self._object(value)
        known = self._known.get(id(thing))
        if known is None:
            known = self._known[id(thing)] = self._take(thing)
        return known

    def _take(self, thing: Any) -> bytes:
        if isinstance(thing, dict):
            return _digest(*(part for key in sorted(thing) for part in
                             (str(key).encode(), self._print_of(thing[key]))))
        if not hasattr(thing, "stream"):
            return _digest(_data(thing))
        extra = {key: value for key, value in thing.extra.items()
                 if key != "Resources"}
        if "Resources" in thing.extra:
            drawn = self._drawing(thing, self._object(thing.extra["Resources"]))
        else:                           # a picture
            drawn = b"".join(map(_data, thing.stream))
        return _digest(self._take(extra), drawn)


def _data(value: Any) -> bytes:
    if isinstance(value, bytes):
        return value
    return value.data if hasattr(value, "data") else str(value).encode()


def _digest(*parts: bytes) -> bytes:
    whole = hashlib.sha256()
    for part in parts:
        whole.update(b"%d:" % len(part))
        whole.update(part)
    return whole.hexdigest().encode()


def _font_prints(document: Any) -> dict[bytes, bytes]:
    """
    Each font of *document* by its name, which says only what it is called.

    The whole files, and not what goes in the PDF: that holds the letters the
    deck uses, and so changes with every word.
    """
    from weasyprint.text.fonts import get_hb_object_data

    prints: dict[bytes, bytes] = {}
    for font in document.fonts.values():
        name = font.hash.encode()
        if name not in prints:          # of each size, the first is what goes in
            prints[name] = _digest(
                repr(sorted(font.variations.items())).encode(),
                _data(get_hb_object_data(font.hb_face) or b""))
    return prints
