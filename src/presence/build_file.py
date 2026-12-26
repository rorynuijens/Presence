"""
build_file.py — Which PDF a build may write over.

A build writes its PDF beside the deck, where a file of that name may already
be: a report from another program, or a copy the writer exported and sent.
Neither is a build's to replace.  So a build ends its PDF with a mark, and only
ever writes over a file that still ends with it.  An export takes the mark off.

The mark is a comment after the end of the PDF, which readers skip.  A program
that saves notes in the PDF writes after the mark or leaves it out, so a build
does not replace those either.
"""

from __future__ import annotations

import logging
import os
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

from .slides.files import write_file

log = logging.getLogger(__name__)

_MARK = b"\n%Presence build\n"

#: How long a cache file that no window came back for is kept.
_KEEP_SECONDS = 30 * 24 * 3600


def is_build(path: Path | None) -> bool:
    """True when *path* is a PDF as a build left it."""
    if path is None:
        return False
    try:
        with path.open("rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - len(_MARK)))
            return f.read() == _MARK
    except OSError:
        return False


def write_build(pdf: bytes, beside: Path | None, spare: Callable[[], Path],
                replace: bool = False) -> Path:
    """
    Write a build's *pdf*, and return where it went.

    That is *beside*, unless something else is there; then it is the file
    *spare* gives.  *replace* says that whatever is there is a build's, as in
    the working folder of a bundle.  Looked at now rather than when the build
    was asked for, because an export may have put a file there since.
    """
    if beside is not None and (
            replace or not os.path.lexists(beside) or is_build(beside)):
        path = beside
    else:
        path = spare()
    write_file(path, pdf + _MARK, sync=False)
    return path


def without_mark(pdf: bytes) -> bytes:
    """A build's *pdf* as something to give away: no build replaces it."""
    return pdf.removesuffix(_MARK)


def cache_file(folder: Path, suffix: str) -> Path:
    """
    A new file in *folder* for what a window builds on the way.

    The window deletes it on closing.  One that crashed could not, so files
    that have been left for a month are cleared here.
    """
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("build-*"):
        try:
            if time.time() - old.stat().st_mtime > _KEEP_SECONDS:
                old.unlink()
        except OSError as e:
            log.debug("Could not clear %s: %s", old, e)
    fd, name = tempfile.mkstemp(prefix="build-", suffix=suffix, dir=folder)
    os.close(fd)
    return Path(name)
