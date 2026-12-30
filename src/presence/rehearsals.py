"""
rehearsals.py — a window's rehearsal timings, and where they are kept.

The timings belong to the document, so they are filed under its path
(``session.rehearsal_path_for``).  A draft that has never been saved has no
path, so its rehearsal is held in memory and written out the first time it
is asked for under a name — which is what its first save gives it.

No GTK; the window owns one and asks it.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path

from .session import rehearsal_path_for
from .slides.rehearsal import Rehearsal, deck_slides

log = logging.getLogger(__name__)


class DeckRehearsals:
    """The rehearsal of whatever document the window holds."""

    def __init__(self) -> None:
        self._cache: dict = {}

    def current(self, path: Path | None) -> Rehearsal | None:
        if path in self._cache:
            return self._cache[path]
        found = self._read(path) if path else None
        if found is None and path is not None and self._cache.get(None):
            # A draft rehearsed before its first save: it is this document.
            found = self._cache.pop(None)
            self._write(path, found)
        self._cache[path] = found
        return found

    def times_for(self, path: Path | None, text: str) -> list[float | None]:
        """The measured time of each slide of *text*, or None for each."""
        slides = deck_slides(text)
        rehearsal = self.current(path)
        return rehearsal.times_for(slides) if rehearsal else [None] * len(slides)

    def record(self, path: Path | None, text: str,
               measured: list[float | None]) -> Rehearsal | None:
        """
        Keep what a rehearsal of *text* measured; return what it replaced.

        The return value is for Undo: hand it to :meth:`restore`.
        """
        before = self.current(path)
        after = (before or Rehearsal()).merged(deck_slides(text), measured)
        self._store(path, after)
        return before

    def restore(self, path: Path | None, previous: Rehearsal | None) -> None:
        """Put back what :meth:`record` replaced."""
        if previous is None:
            self._cache[path] = None
            if path is not None:
                rehearsal_path_for(path).unlink(missing_ok=True)
            return
        self._store(path, previous)

    def _store(self, path: Path | None, rehearsal: Rehearsal) -> None:
        self._cache[path] = rehearsal
        if path is not None:
            self._write(path, rehearsal)

    @staticmethod
    def _write(path: Path, rehearsal: Rehearsal) -> None:
        """Keep *rehearsal*, and whose it is."""
        rehearsal.deck = str(path.resolve())
        rehearsal.write(rehearsal_path_for(path))

    def _read(self, path: Path) -> Rehearsal | None:
        """
        The times kept for *path*, noting that its deck is still in use.

        What is not used for long is cleared away (session.prune_rehearsals).
        """
        kept = rehearsal_path_for(path)
        found = Rehearsal.read(kept)
        try:
            if found is not None and found.slides and not found.deck:
                self._write(path, found)        # from before 1.32
            elif found is not None:
                os.utime(kept)
        except OSError as e:
            log.warning("Could not note that %s was used: %s", kept.name, e)
        return found
