"""Decks and saves for the tests, made without a document or a file chooser."""

from __future__ import annotations

from presence.model import Deck
from presence.model.deck import Slide


def deck_of(slides: list[str], meta: dict | None = None,
            start_lines: list[int] | None = None) -> Deck:
    """
    A deck made of slide texts that have already been split apart.

    Without *start_lines* the slides have no line numbers, so nothing
    rendered from them can point back at a line.
    """
    meta = dict(meta or {})
    made = [Slide(index=i, source=src, start=0, end=len(src),
                  start_line=start_lines[i] if start_lines else None, meta=meta)
            for i, src in enumerate(slides)]
    return Deck(text="\n\n---\n\n".join(slides), meta=meta, slides=tuple(made))


def save_as(documents, path, on_done=None) -> None:
    """Save the document as if the writer had typed *path* in the chooser."""
    from presence.file_dialogs import check_destination
    chooser = documents.chooser
    check_destination(chooser._win, path, chooser._endings(),
                      on_chosen=lambda path: chooser._save(path, on_done),
                      on_error=chooser._win.show_error)
