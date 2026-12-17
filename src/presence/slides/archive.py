"""
archive.py — Unpack a zip file without letting it take over the disk.

Presence opens two kinds of zip: a ``.pres`` bundle and a theme package.
Both can arrive from someone else, so both are checked before anything is
written:

* **How much it holds.**  A zip can be tiny on the way in and enormous once
  unpacked.  We add up the sizes its entries say they unpack to, and refuse
  the file if the total, or the number of entries, is over the limit.  The
  sizes can be trusted as a ceiling: Python's zipfile stops reading an entry
  at its stated size, so an entry cannot grow past what it claims.
* **Where it writes.**  Every entry has to land inside the folder we are
  unpacking into.  A name like ``../../.bashrc`` is refused.

Python's zipfile never creates symbolic links.  An entry stored as a link
comes out as an ordinary small file holding the link's target as text, so
links need no check of their own.
"""

from __future__ import annotations

import zipfile
from pathlib import Path, PurePosixPath

# A bundle carries the deck's photographs, so it may be large.
PRES_MAX_BYTES   = 2 * 1024 ** 3        # 2 GiB unpacked
PRES_MAX_ENTRIES = 10_000

# A theme is a stylesheet, some fonts and perhaps a few pictures.
THEME_MAX_BYTES   = 256 * 1024 ** 2     # 256 MiB unpacked
THEME_MAX_ENTRIES = 2_000


class ArchiveRefused(ValueError):
    """A zip that is not safe to unpack.  The message says why, for the writer."""


def _megabytes(n: int) -> str:
    return f"{n / 1024 ** 2:,.0f} MB"


def check_archive(zf: zipfile.ZipFile, *, max_bytes: int,
                  max_entries: int) -> list[zipfile.ZipInfo]:
    """
    Return the entries of *zf*, or raise :class:`ArchiveRefused`.

    Refuses a zip with more than *max_entries* entries, or one that would
    unpack to more than *max_bytes*, or one with a name that would climb
    out of the folder it is unpacked into.
    """
    infos = zf.infolist()
    if len(infos) > max_entries:
        raise ArchiveRefused(
            f"It holds {len(infos):,} files. The most Presence will "
            f"unpack is {max_entries:,}.")
    total = sum(i.file_size for i in infos)
    if total > max_bytes:
        raise ArchiveRefused(
            f"It would unpack to {_megabytes(total)}. The most Presence "
            f"will unpack is {_megabytes(max_bytes)}.")
    for info in infos:
        name = PurePosixPath(info.filename.replace("\\", "/"))
        if name.is_absolute() or ".." in name.parts:
            raise ArchiveRefused(
                f"The entry “{info.filename}” would be written outside "
                "the folder it is unpacked into.")
    return infos


def safe_extract(zf: zipfile.ZipFile, dest: Path, *, max_bytes: int,
                 max_entries: int) -> list[zipfile.ZipInfo]:
    """Check *zf* (see :func:`check_archive`), then unpack it into *dest*."""
    infos = check_archive(zf, max_bytes=max_bytes, max_entries=max_entries)
    zf.extractall(dest)
    return infos


def top_level_names(infos: list[zipfile.ZipInfo]) -> set[str]:
    """The first part of every entry's name: the folders (and files) at its root."""
    tops: set[str] = set()
    for info in infos:
        parts = PurePosixPath(info.filename.replace("\\", "/")).parts
        if parts:
            tops.add(parts[0])
    return tops


def has_root_files(infos: list[zipfile.ZipInfo]) -> bool:
    """True when any file sits at the zip's root rather than inside a folder."""
    for info in infos:
        if info.is_dir():
            continue
        if len(PurePosixPath(info.filename.replace("\\", "/")).parts) == 1:
            return True
    return False
