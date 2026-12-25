"""
guide.py — The deck that shows how to use Presence, by being one.

``guide/guide.md`` and its pictures are installed with the app.  The window
opens the guide as an unsaved deck, never as the installed file, which may be
read-only: the reader can change anything, and saving asks for a place.

An unsaved deck has no folder of its own, so a relative address in one can
only mean one of the guide's pictures.  Every unsaved deck therefore reads
those addresses from :data:`FOLDER`.  That needs nothing remembered about
where a deck came from, so the pictures also survive a restored draft, and
slides copied from the guide into a new deck.
"""

from __future__ import annotations

from pathlib import Path

#: The guide's own folder, which is also where its ``assets/`` is.
FOLDER = Path(__file__).resolve().parent.parent / "guide"


def text() -> str:
    """The guide, as Markdown."""
    return (FOLDER / "guide.md").read_text(encoding="utf-8")
