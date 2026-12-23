"""
spelling.py — Spell checking, where libspelling is installed.

Without it the editor simply does not underline.
"""

from __future__ import annotations

import logging

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gio, Gtk

from ..slides.spellscope import language_of, unchecked_ranges
from .buffer_text import BufferText
from .source_view import GtkSource

try:
    gi.require_version("Spelling", "1")
    from gi.repository import Spelling
    SPELLING_AVAILABLE = True
except (ValueError, ImportError):
    Spelling = None
    SPELLING_AVAILABLE = False

log = logging.getLogger(__name__)

#: GtkSourceView's name for "text a spell checker leaves alone".  libspelling
#: asks the buffer whether a position carries this class, and a class is just
#: a tag of this name.
NO_SPELL_TAG = "gtksourceview:context-classes:no-spell-check"


class SpellCheck:
    """Underlines misspelt words, in prose and in the deck's language."""

    def __init__(self, view: Gtk.TextView, text: BufferText) -> None:
        self._text   = text
        self._buffer = text.buffer
        self._ranges: list = []
        #: The language set on the checker, "" for the desktop's own.
        self.language = ""
        self._adapter = None
        if not SPELLING_AVAILABLE or GtkSource is None:
            return
        try:
            Spelling.init()
            checker = Spelling.Checker.get_default()
            adapter = Spelling.TextBufferAdapter.new(self._buffer, checker)
        except Exception:                       # no provider, no dictionaries
            log.warning("Spell checking is unavailable", exc_info=True)
            return
        adapter.set_enabled(True)
        view.insert_action_group("spelling", adapter)
        self._adapter = adapter

    @property
    def available(self) -> bool:
        """Whether anything is being checked."""
        return self._adapter is not None

    def menu(self) -> Gio.MenuModel | None:
        """Suggestions, and "Add to dictionary", for the word clicked on."""
        return self._adapter.get_menu_model() if self._adapter else None

    def rescan(self) -> None:
        """
        Keep the checker off what is not prose, and on the deck's language.

        Runs when the writer stops typing: the ranges are re-read from the
        text, and the tag is only moved when they differ from last time, so a
        pause in a long deck does not cost a buffer-wide re-tag.
        """
        if self._adapter is None:
            return
        text = self._text.read()
        language = language_of(text)
        if language != self.language:
            self.language = language
            self._adapter.set_language(language)

        ranges = unchecked_ranges(text)
        if ranges == self._ranges:
            return
        self._ranges = ranges
        buf = self._buffer
        table = buf.get_tag_table()
        tag = table.lookup(NO_SPELL_TAG) or buf.create_tag(NO_SPELL_TAG)
        buf.remove_tag(tag, buf.get_start_iter(), buf.get_end_iter())
        for start, end in ranges:
            buf.apply_tag(tag, buf.get_iter_at_offset(start),
                          buf.get_iter_at_offset(end))
