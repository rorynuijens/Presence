"""
limits.py — How much a file may hold, and how long a deck may take.

A deck, a bundle, a theme and a picture can all come from someone else
(decision 0026), so each has a limit.  They are all here, and so are the two
ways of holding something to one: a stream is read with :func:`read_at_most`,
and a zip is checked by ``archive.py`` against an :class:`Unpacked`.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

_MB = 1024 ** 2


@dataclass(frozen=True)
class Unpacked:
    """The most a zip may unpack to."""
    bytes:   int
    entries: int


#: A bundle carries the deck's photographs, so it may be large.
BUNDLE = Unpacked(2048 * _MB, 10_000)
#: A theme is a stylesheet, some fonts and perhaps a few pictures.
THEME = Unpacked(256 * _MB, 2_000)

#: The most pixels a picture may have.  Each takes 4 bytes once unpacked, so
#: this is 300 MB, whatever the file's own size: 20 KB can hold 169 million.
#: The largest cameras in common use have 61 million.
PICTURE_PIXELS = 75_000_000
#: A deck, or a theme's stylesheet.  Text alone is never near it, but a picture
#: can be written inside its address.
TEXT_BYTES = 50 * _MB
#: A logo goes into every slide.
LOGO_BYTES = 5 * _MB

# ── From the web ──────────────────────────────────────────────────────────────

#: No picture on a slide needs more, and a server can go on sending for ever.
WEB_PICTURE_BYTES = 50 * _MB
#: From asking for a picture to having all of it.
WEB_PICTURE_SECONDS = 30.0
#: Everything one render loads together.
WEB_ALL_BYTES = 200 * _MB
WEB_ALL_SECONDS = 180.0

# ── Drawing ───────────────────────────────────────────────────────────────────

#: How long a build may go without getting any further.  Not how long it may
#: take: a long deck keeps moving on, and one slide seldom takes a second.
STALL_SECONDS = 60.0
#: How long a build may take in all, for a deck that moves on for ever.
BUILD_SECONDS = 15 * 60.0
#: The same as the first, for the live picture of the slide being edited.
LIVE_SECONDS = 20.0
#: What one slide gets by itself, when looking for the one that is too slow.
ONE_SLIDE_SECONDS = 10.0


class TooLarge(ValueError):
    """There is more of it than there may be."""


class _Readable(Protocol):
    def read(self, size: int, /) -> bytes: ...


def read_at_most(stream: _Readable, most: int) -> bytes:
    """All that *stream* holds, or :class:`TooLarge` past *most* bytes."""
    body = bytearray()
    while piece := stream.read(min(_MB, most + 1 - len(body))):
        body += piece
        if len(body) > most:
            raise TooLarge(f"More than {megabytes(most)}")
    return bytes(body)


def megabytes(n: int) -> str:
    return f"{n / _MB:,.0f} MB"
