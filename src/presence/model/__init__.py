"""
presence.model — the document, read once.

:func:`parse_deck` turns a document's text into a :class:`Deck`: its
settings and its :class:`Slide` objects, each knowing where it sits in the
text and what it says.  Everything that needs to know about the slides asks
a deck instead of splitting the text again.

No GTK here, and none may be added: the command-line tool builds decks too.
"""

from .deck import Deck, Image, Slide, parse_deck

__all__ = ["Deck", "Image", "Slide", "parse_deck"]
