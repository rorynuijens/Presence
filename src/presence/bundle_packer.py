"""
bundle_packer.py — Packing a bundle without holding up the window.

A .pres holds the deck's photographs, so packing one can take seconds.  It
happens on a thread, one bundle at a time and in the order asked for, and the
answer comes back on the main thread.

The thread reads the bundle's working folder.  So whoever is about to remove
that folder calls :meth:`BundlePacker.finish` first; a folder that disappears
halfway would leave files out of the bundle.
"""

from __future__ import annotations

import hashlib
import logging
import threading
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import gi
gi.require_version("GLib", "2.0")
from gi.repository import GLib

from .disk_watch import Stamp, stamp_of
from .slides import bundle

log = logging.getLogger(__name__)

#: Called with what went wrong, or None, and what the bundle looks like now.
Packed = Callable[[Exception | None, Stamp | None], None]


@dataclass(eq=False)
class _Job:
    pres_path:  Path
    slides:     Path
    theme_text: str | None
    on_done:    Packed
    error:      Exception | None = None
    stamp:      Stamp | None     = None


class BundlePacker:
    """Packs one window's bundles.  Its methods are for the main thread."""

    def __init__(self) -> None:
        self._waiting: deque[_Job] = deque()
        self._job:     _Job | None = None
        self._thread:  threading.Thread | None = None
        # The last bundle packed or opened, what its folder held then, and
        # what the file looked like.  While all three still hold, there is
        # nothing to write.
        self._last: tuple[Path, str, Stamp | None] | None = None

    def pack(self, pres_path: Path, slides: Path, on_done: Packed,
             theme_text: str | None = None) -> None:
        """
        Pack the folder *slides* is in over the bundle at *pres_path*.

        With *theme_text*, the bundle's copy of the theme that deck names is
        refreshed first.
        """
        self._waiting.append(_Job(pres_path, slides, theme_text, on_done))
        self._start_next()

    def opened(self, pres_path: Path, folder: Path) -> None:
        """*folder* is what *pres_path* holds, so it needs no packing yet."""
        self.finish()
        self._last = (pres_path, contents_of(folder), stamp_of(pres_path))

    @property
    def busy(self) -> bool:
        return self._job is not None

    def finish(self) -> None:
        """Wait until everything asked for is packed, and report it all."""
        while self._job is not None and self._thread is not None:
            self._thread.join()
            self._deliver(self._job)

    def _start_next(self) -> None:
        if self._job is None and self._waiting:
            self._job = self._waiting.popleft()
            self._thread = threading.Thread(
                target=self._work, args=(self._job,), daemon=True)
            self._thread.start()

    def _work(self, job: _Job) -> None:
        try:
            self._pack(job)
        except Exception as exc:            # reported to the writer
            job.error = exc
        GLib.idle_add(self._deliver, job)

    def _pack(self, job: _Job) -> None:
        folder = job.slides.parent
        if job.theme_text is not None:
            try:
                bundle.carry_theme(folder, job.theme_text)
            except OSError as e:
                log.warning("Could not copy the theme into the bundle: %s", e)
        # Looked at before packing: a file that changes meanwhile has to
        # count as changed the next time.
        now = (job.pres_path, contents_of(folder), stamp_of(job.pres_path))
        if now[2] is None or now != self._last:
            bundle.pack(job.pres_path, folder, job.slides)
        job.stamp = stamp_of(job.pres_path)
        self._last = (*now[:2], job.stamp)

    def _deliver(self, job: _Job) -> bool:
        # finish() may have reported this one before the main loop got to it.
        if job is self._job:
            self._job = self._thread = None
            self._start_next()
            job.on_done(job.error, job.stamp)
        return GLib.SOURCE_REMOVE


def contents_of(folder: Path) -> str:
    """
    What *folder* holds, as one short text that differs when any of it does.

    Files are told apart by size and time, but the deck is read: every save
    writes it again, also when nothing in it changed.
    """
    seen = hashlib.sha256()
    for path in bundle.files_in(folder):
        st = path.stat()
        what = f"{st.st_size} {st.st_mtime_ns}"
        if path.name == bundle.SLIDES_NAME:
            what = hashlib.sha256(path.read_bytes()).hexdigest()
        seen.update(f"{path.relative_to(folder)}\0{what}\0".encode(
            "utf-8", "surrogateescape"))
    return seen.hexdigest()
