"""
slide_controller.py — Moving, adding, duplicating and deleting slides.

The strip and the editor ask for these; ``slides/slide_ops.py`` works out
what each does to the text.  This class makes the change in the buffer and
tells the rest of the window about it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

import gi
gi.require_version("GLib", "2.0")
from gi.repository import GLib

from .handlers import connect
from .i18n import _
from .slides import slide_ops

if TYPE_CHECKING:                       # imported for the annotations only
    from .editor import Editor
    from .settle_clock import SettleClock
    from .sidebar import Sidebar

#: What a new slide says.
_NEW_SLIDE = "## New slide\n\nYour content here."


class SlideHost(Protocol):
    """What this class needs from the window it belongs to."""

    editor: Editor
    clock:  SettleClock

    def mark_modified(self) -> None: ...
    def show_toast(self, message: str, timeout: int = ...,
                   button: str | None = ..., on_button=...) -> None: ...


class SlideController:
    """Every edit that acts on a whole slide."""

    def __init__(self, window: SlideHost) -> None:
        self._win = window

    def attach(self, sidebar: Sidebar, editor: Editor) -> None:
        """Listen to the strip and the editor for what to do to a slide."""
        connect(sidebar, "slide-insert-after", self._on_insert_after)
        connect(sidebar, "slides-reordered",   self._on_reordered)
        connect(sidebar, "slide-move",         self._on_move)
        connect(sidebar, "slide-duplicate",    self._on_duplicate)
        connect(sidebar, "slide-delete",       self._on_delete)
        connect(sidebar, "slide-skip",         self._on_skip)
        connect(sidebar, "section-skip",       self._on_skip_section)
        connect(editor, "move-slide",          self._on_editor_move)
        connect(editor, "new-slide",           self._on_editor_new)

    def _on_insert_after(self, _sidebar, after_index: int) -> None:
        self._insert_after(after_index)

    def _on_editor_new(self, editor) -> None:
        self._insert_after(editor.deck().slide_at(editor.get_cursor_offset()))

    def _insert_after(self, after_index: int) -> None:
        """Put a new slide in after *after_index*, and take the writer to it."""
        edit = slide_ops.insert_slide(self._win.editor.get_text(), after_index,
                                      _NEW_SLIDE)
        self._apply(edit)

        # Spelled out rather than a lambda returning a tuple: idle_add keeps
        # calling anything that returns a true value.
        def _scroll_to_the_new_slide() -> bool:
            self._win.editor.scroll_to_slide(edit.slide)
            return GLib.SOURCE_REMOVE
        GLib.idle_add(_scroll_to_the_new_slide)

    def _on_reordered(self, _sidebar, from_idx: int, to_idx: int) -> None:
        """A row was dragged: move that slide's text, and only that."""
        self._apply(
            slide_ops.move_slide_to(self._win.editor.get_text(), from_idx, to_idx))

    def _apply(self, edit: slide_ops.SlideEdit | None) -> bool:
        """
        Make *edit* in the buffer as one undo step and tell the rest of the
        window.  Only the edit's own range is rewritten, so every other slide
        keeps its text, its spacing and its marks.
        """
        if edit is None:
            return False
        self._win.editor.apply_edit(edit.start, edit.end, edit.text, edit.cursor)
        self._win.mark_modified()
        self._win.clock.document_replaced(self._win.editor.get_text(), edit.slide)
        return True

    def _apply_in_strip(self, sidebar: Sidebar,
                        edit: slide_ops.SlideEdit | None) -> bool:
        """Make *edit*, and leave the keyboard in the strip, on its slide."""
        if edit is None or not self._apply(edit):
            return False
        sidebar.focus_slide(edit.slide)
        return True

    def _on_move(self, sidebar, index: int, delta: int) -> None:
        text = self._win.editor.get_text()
        self._apply_in_strip(sidebar, slide_ops.move_slide(text, index, delta))

    def _on_editor_move(self, _editor, delta: int) -> None:
        text = self._win.editor.get_text()
        cursor = self._win.editor.get_cursor_offset()
        index = slide_ops.slide_at(text, cursor)
        self._apply(slide_ops.move_slide(text, index, delta, cursor))

    def _on_duplicate(self, sidebar, index: int) -> None:
        self._apply_in_strip(
            sidebar, slide_ops.duplicate_slide(self._win.editor.get_text(), index))

    def _on_skip(self, sidebar, index: int) -> None:
        self._apply_in_strip(
            sidebar, slide_ops.toggle_skip(self._win.editor.get_text(), index))

    def _on_skip_section(self, sidebar, index: int) -> None:
        self._apply_in_strip(
            sidebar,
            slide_ops.toggle_skip_section(self._win.editor.get_text(), index))

    def _on_delete(self, sidebar, index: int) -> None:
        if self._apply_in_strip(
                sidebar, slide_ops.delete_slide(self._win.editor.get_text(), index)):
            self._win.show_toast(_("Slide deleted"), button=_("Undo"),
                                 on_button=self._win.editor.undo)
