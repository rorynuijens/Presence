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
import threading
import time
from collections.abc import Callable
from pathlib import Path

from . import scratch
from .slides.files import write_file
from .slides.worker import Stopped

log = logging.getLogger(__name__)

_MARK = b"\n%Presence build\n"

#: How long a file that a Presence before 1.20 built in the cache is kept.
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


class BuildFolder:
    """
    A folder in the cache, for what one window builds on the way.

    It is made when something is first written, and reused by every build.
    A build runs on a thread and may still be busy when its window closes, so
    after :meth:`close` there is no folder any more, whoever asks.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._folder: Path | None = None
        self.closed = False

    def file(self, suffix: str) -> Path:
        """The file for *suffix*.  Raises Stopped once this is closed."""
        with self._lock:
            if self.closed:
                raise Stopped
            # The cache is anybody's to empty, also while a window is open.
            if self._folder is None or not self._folder.is_dir():
                self._folder = scratch.make(scratch.cache_folder())
            return self._folder / f"build{suffix}"

    def close(self) -> None:
        """Remove the folder for good.  Can be called again, to be sure."""
        with self._lock:
            self.closed = True
            folder = self._folder
        if folder is not None:
            scratch.remove(folder)

    def empty(self) -> None:
        """Remove the folder.  The next build makes another."""
        with self._lock:
            folder, self._folder = self._folder, None
        if folder is not None:
            scratch.remove(folder)


def clear_abandoned() -> None:
    """
    Delete what windows that crashed left in the cache.

    Before 1.20 that was a file of its own, which nothing says is still in
    use, so those have to be a month old.
    """
    parent = scratch.cache_folder()
    scratch.clear_abandoned(parent)
    for old in parent.glob("build-*"):
        try:
            if time.time() - old.stat().st_mtime > _KEEP_SECONDS:
                old.unlink()
        except OSError as e:
            log.debug("Could not clear %s: %s", old, e)
