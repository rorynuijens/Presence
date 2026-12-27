"""
actions.py — The formatting commands.

Published as the "editor" action group, which is how the overflow menu and
the text's context menu (``ui/editor.blp``) reach them by name.
"""

from __future__ import annotations

from collections.abc import Callable

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gio, Gtk

from . import formatting
from ..handlers import connect_call


def selection_bounds(buffer: Gtk.TextBuffer) -> tuple | None:
    """
    Return (start, end) iters for the selection, or None if there is none.

    PyGObject's override of gtk_text_buffer_get_selection_bounds() drops
    the C function's gboolean and returns an empty tuple when nothing is
    selected — never the three values the C signature suggests.
    """
    bounds = buffer.get_selection_bounds()
    return bounds if bounds else None


def selected_text(buffer: Gtk.TextBuffer) -> tuple[str, bool]:
    """The selected text, and whether there was a selection at all."""
    bounds = selection_bounds(buffer)
    if bounds is None:
        return "", False
    return buffer.get_text(*bounds, True), True


class EditorActions:
    """Writes Markdown at the cursor, or around the selection."""

    def __init__(self, view: Gtk.TextView) -> None:
        self._view   = view
        self._buffer = view.get_buffer()
        #: Every command by its action name.
        self.commands: dict[str, Callable[[], None]] = {
            "heading-1":     lambda: self._heading(1),
            "heading-2":     lambda: self._heading(2),
            "heading-3":     lambda: self._heading(3),
            "bold":          self.bold,
            "italic":        self.italic,
            "strikethrough": lambda: self._toggle("~~", "text"),
            "inline-code":   lambda: self._toggle("`", "code"),
            "code-block":    self._code_block,
            "blockquote":    lambda: self._line_prefix("> "),
            "bullet-list":   lambda: self._line_prefix("- "),
            "numbered-list": lambda: self._line_prefix("1. "),
            "link":          self.link,
            "comment":       self.comment,
        }

    def group(self) -> Gio.SimpleActionGroup:
        """The commands as actions, for a widget to publish."""
        group = Gio.SimpleActionGroup()
        for name in self.commands:
            action = Gio.SimpleAction.new(name, None)
            connect_call(action, "activate", self._run, name)
            group.add_action(action)
        return group

    def _run(self, name: str) -> None:
        self.commands[name]()

    def insert(self, text: str) -> None:
        self._buffer.begin_user_action()
        try:
            if self._buffer.get_has_selection():
                self._buffer.delete_selection(True, True)
            self._buffer.insert_at_cursor(text)
        finally:
            self._buffer.end_user_action()
        self._view.grab_focus()

    # ── Slide structure ───────────────────────────────────────────────────────

    def two_columns(self) -> None:
        self.insert(formatting.TWO_COLUMNS)

    def reveal_step(self) -> None:
        self.insert(formatting.REVEAL_STEP)

    def speaker_notes(self) -> None:
        self.insert(formatting.SPEAKER_NOTES)

    def table(self, cols: int, rows: int) -> None:
        self.insert(formatting.table(cols, rows))

    def comment(self) -> None:
        self.insert(formatting.COMMENT)
        insert = self._buffer.get_iter_at_mark(self._buffer.get_insert())
        insert.backward_chars(4)
        self._buffer.place_cursor(insert)

    # ── Formatting ────────────────────────────────────────────────────────────

    def bold(self) -> None:
        self._toggle("**", "bold text")

    def italic(self) -> None:
        self._toggle("*", "italic text")

    def link(self) -> None:
        selected, has_sel = selected_text(self._buffer)
        self.insert(f"[{selected if has_sel else 'link text'}](url)")
        if not has_sel:
            self._select_placeholder("link text")

    def _toggle(self, mark: str, placeholder: str) -> None:
        """
        Put *mark* round the selected words, or take it off them.

        The words stay selected, so the same key undoes it.  With nothing
        selected it writes *placeholder* to type over, and at the end of a
        marked piece it steps out of it.
        """
        buf = self._buffer
        text = buf.get_text(*buf.get_bounds(), True)
        bounds = selection_bounds(buf)
        if bounds is None:
            at = buf.get_iter_at_mark(buf.get_insert()).get_offset()
            if formatting.closes_here(text, at, mark):
                buf.place_cursor(buf.get_iter_at_offset(at + len(mark)))
                self._view.grab_focus()
                return
            self.insert(f"{mark}{placeholder}{mark}")
            first, last = at + len(mark), at + len(mark) + len(placeholder)
        else:
            start, end = (it.get_offset() for it in bounds)
            edit = formatting.toggle(text, start, end, mark)
            buf.select_range(buf.get_iter_at_offset(edit.start),
                             buf.get_iter_at_offset(edit.end))
            self.insert(edit.text)
            first, last = edit.words
        buf.select_range(buf.get_iter_at_offset(first),
                         buf.get_iter_at_offset(last))

    def _code_block(self) -> None:
        selected, has_sel = selected_text(self._buffer)
        self.insert(f"```\n{selected if has_sel else 'code here'}\n```")
        if not has_sel:
            self._select_placeholder("code here")

    def _heading(self, level: int) -> None:
        self._buffer.begin_user_action()
        try:
            line_no = self._buffer.get_iter_at_mark(
                self._buffer.get_insert()).get_line()
            ok, start = self._buffer.get_iter_at_line(line_no)
            if not ok:
                return
            end = start.copy()
            end.forward_to_line_end()
            line = self._buffer.get_text(start, end, True)
            self._buffer.delete(start, end)
            ok, start = self._buffer.get_iter_at_line(line_no)
            if ok:
                self._buffer.insert(start, formatting.heading(line, level))
        finally:
            self._buffer.end_user_action()
        self._view.grab_focus()

    def _line_prefix(self, prefix: str) -> None:
        self._buffer.begin_user_action()
        try:
            insert = self._buffer.get_iter_at_mark(self._buffer.get_insert())
            ok, it = self._buffer.get_iter_at_line(insert.get_line())
            if ok:
                self._buffer.insert(it, prefix)
        finally:
            self._buffer.end_user_action()
        self._view.grab_focus()

    def _select_placeholder(self, placeholder: str) -> None:
        insert = self._buffer.get_iter_at_mark(self._buffer.get_insert())
        end    = insert.copy()
        start  = insert.copy()
        start.backward_chars(len(placeholder))
        if self._buffer.get_text(start, end, True) == placeholder:
            self._buffer.select_range(start, end)
