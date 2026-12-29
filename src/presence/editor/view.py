"""
view.py — The editor widget, and what the rest of the app asks of it.

The parts are in the modules beside this one.  This puts them together and
runs them in the right order on every change to the text.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from contextlib import contextmanager
from os.path import commonprefix
from pathlib import Path
from typing import Any

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk

from ..handlers import Weakly, connect, connect_call
from ..model import Deck
from ..resources import ui_path
from .actions import EditorActions
from .buffer_text import BufferText
from .colours import apply_scheme
from .find_bar import FindBar
from .image_files import DeckFolder
from .line_overlays import FoldRules, SlideBands
from .markup_tags import MarkupTags
from .picture_cursor import PictureCursor, Place
from .pictures import Pictures
from .slide_blocks import SlideBlocks
from .source_view import GtkSource, build_view
from .spelling import SpellCheck
from .table_popover import TablePopover


@Gtk.Template(resource_path=ui_path("editor"))
class Editor(Gtk.Box):
    """
    Markdown editor with a slide toolbar, find and replace, and pictures.

    Signals:
        changed (text: str)  — emitted on every buffer change, undebounced.
            How long an edit is worth waiting for is not this widget's to
            decide.  :class:`settle_clock.SettleClock` owns that; this says
            only that the text moved.
        cursor-moved  — the cursor went somewhere else in the text, or the
            text around it changed, replaced documents included.  Emitted
            while an edit is still going on, so look a moment later.
    """

    __gtype_name__ = "PresenceEditor"

    __gsignals__ = {
        "changed": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "cursor-moved": (GObject.SignalFlags.RUN_FIRST, None, ()),
        # Something the writer needs told about, raised from a place with no
        # window reference of its own. The window turns it into a toast.
        "notify-user": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        # Alt+Up / Alt+Down: move the slide under the cursor one place.  The
        # argument is -1 (up) or +1 (down).  The editor only hears the key;
        # the window owns the document and decides what the move does.
        "move-slide": (GObject.SignalFlags.RUN_FIRST, None, (int,)),
        # The toolbar's button: add a slide after the one under the cursor.
        "new-slide": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    _find_revealer: Gtk.Revealer       = Gtk.Template.Child("find_revealer")
    _find_bar:      FindBar            = Gtk.Template.Child("find_bar")
    _text_scroll:   Gtk.ScrolledWindow = Gtk.Template.Child("text_scroll")
    _bands:         SlideBands         = Gtk.Template.Child("bands")
    _folds:         FoldRules          = Gtk.Template.Child("folds")
    _new_slide_btn: Gtk.Button         = Gtk.Template.Child("new_slide_btn")
    _columns_btn:   Gtk.Button         = Gtk.Template.Child("columns_btn")
    _step_btn:      Gtk.Button         = Gtk.Template.Child("step_btn")
    _notes_btn:     Gtk.Button         = Gtk.Template.Child("notes_btn")
    _image_btn:     Gtk.Button         = Gtk.Template.Child("image_btn")
    _table_btn:     Gtk.Button         = Gtk.Template.Child("table_btn")
    _context_menu:  Gio.Menu           = Gtk.Template.Child("context_menu")

    def __init__(self) -> None:
        super().__init__()
        self._table_popover: TablePopover | None = None
        self._font_size: int = 13
        self._line_length: int = 64  # column position for margin guide

        self._view, self._buffer = build_view()
        self._css_provider = Gtk.CssProvider()
        self._view.get_style_context().add_provider(
            self._css_provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self._apply_font_css()
        self._update_wrap_margin()

        self.text    = BufferText(self._buffer)
        self.tags    = MarkupTags(self.text)
        self.blocks  = SlideBlocks(self.text, redraw=Weakly(self._redraw_overlays))
        self.folder  = DeckFolder()
        self.actions = EditorActions(self._view)
        self.picture = PictureCursor(self.text)
        self.pictures = Pictures(
            self._view, self.text, self.folder, self.actions.insert,
            lambda message: self.emit("notify-user", message))
        self._bands.attach(self._view, self.blocks)
        self._folds.attach(self._view, self.blocks)
        self._find_bar.attach(self._view)

        self._apply_style()
        if GtkSource is None:
            # Nothing opens the space between lines these are drawn in.
            self._bands.set_visible(False)
            self._folds.set_visible(False)
        self._connect_buffer()
        self._publish_actions()
        self.spelling = SpellCheck(self._view, self.text)
        if self.spelling.available:
            self._context_menu.prepend_section(None, self.spelling.menu())
        self._view.set_extra_menu(self._context_menu)
        self._text_scroll.set_child(self._view)
        self._connect_view()
        self._connect_toolbar()
        self._follow_system_style()
        GLib.idle_add(self._on_blocks_moved)

    # ── Setting up ────────────────────────────────────────────────────────────

    def _connect_buffer(self) -> None:
        """
        What one change to the text sets off, in this order.

        The rest of the app hears of it, the lines it touched are tagged, and
        then the slides are found again and the one being written is marked.
        """
        connect(self._buffer, "changed", self._on_buffer_changed)
        connect(self._buffer, "changed", self.tags.retag_changed)
        connect(self._buffer, "changed", self._on_blocks_moved)
        connect(self._buffer, "mark-set", self._on_cursor_moved)
        # Both, because a document swapped for another can leave the cursor
        # at the same offset.  Never blocked, unlike "changed" above.
        for signal in ("notify::cursor-position", "changed"):
            connect_call(self._buffer, signal, self.emit, "cursor-moved")

    def _publish_actions(self) -> None:
        self.actions.commands |= {
            "find":         self.show_find,
            "find-replace": self.show_find_replace,
        }
        self.insert_action_group("editor", self.actions.group())

    def _connect_view(self) -> None:
        connect_call(self._text_scroll.get_vadjustment(), "value-changed",
                     self._redraw_overlays)
        connect_call(self._find_bar, "close", self.hide_find)
        self.pictures.listen()

        # Alt+Up and Alt+Down.  In the capture phase, because GtkSourceView
        # binds the same keys to "move line" and would otherwise answer first.
        keys = Gtk.EventControllerKey()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        connect(keys, "key-pressed", self._on_slide_move_key)
        self._view.add_controller(keys)

        # Clicking a picture opens its settings.  On "released", because by
        # then GTK has moved the insertion mark to where the click landed, so
        # the cursor's line is the one that was clicked.
        click = Gtk.GestureClick()
        click.set_button(1)
        connect(click, "released", self._on_click)
        self._view.add_controller(click)

    def _connect_toolbar(self) -> None:
        for button, act in (
            (self._new_slide_btn, self._ask_for_a_slide),
            (self._columns_btn,   self.actions.two_columns),
            (self._step_btn,      self.actions.reveal_step),
            (self._notes_btn,     self.actions.speaker_notes),
            (self._image_btn,     self.pictures.choose),
            (self._table_btn,     self._open_table_popover),
        ):
            connect_call(button, "clicked", act)

    def _ask_for_a_slide(self) -> None:
        self.emit("new-slide")

    def _follow_system_style(self) -> None:
        # The style manager is a singleton that outlives every window, so a
        # handler left on it would keep this editor and its buffer alive after
        # the window closed; it comes off when the widget leaves its window.
        self._style_manager = Adw.StyleManager.get_default()
        self._dark_handler: int | None = connect_call(
            self._style_manager, "notify::dark", self._apply_style)
        connect(self, "notify::root", self._on_root_changed)

    def _on_root_changed(self, *_args) -> None:
        """Let go of the style manager once this editor has no window."""
        if self.get_root() is None and self._dark_handler is not None:
            self._style_manager.disconnect(self._dark_handler)
            self._dark_handler = None

    # ── How it looks ──────────────────────────────────────────────────────────

    def _apply_style(self) -> None:
        """Colour the text for the system style, now and when it changes."""
        if GtkSource is None:
            return
        apply_scheme(self._buffer)
        self.tags.recolour()
        self.blocks.recolour()

    def _apply_font_css(self) -> None:
        """Apply the current font size via CSS."""
        size = str(self._font_size)
        css = "textview { font-family: Monospace; font-size: " + size + "pt; }"
        self._css_provider.load_from_string(css)

    def apply_settings(self, settings: Mapping[str, Any]) -> None:
        """Take on *settings*, by their names in ``prefs.EditorPrefs``."""
        for name, take in (
            ("font_size",        self.set_font_size),
            ("line_length",      self.set_line_length),
            ("syntax_highlight", self.set_syntax_highlight),
            ("line_numbers",     self.set_line_numbers),
            ("highlight_line",   self.set_highlight_current_line),
            ("auto_indent",      self.set_auto_indent),
            ("spaces_tabs",      self.set_spaces_instead_of_tabs),
        ):
            if name in settings:
                take(settings[name])

    def set_font_size(self, pt: int) -> None:
        pt = max(8, min(pt, 32))
        if pt == self._font_size:
            return
        self._font_size = pt
        self._apply_font_css()

    def set_line_length(self, cols: int) -> None:
        """Update the column guide position."""
        self._line_length = cols
        self._update_wrap_margin()

    def _update_wrap_margin(self) -> None:
        """Update the GtkSourceView column guide to _line_length columns."""
        if GtkSource is None:
            return
        cols = self._line_length
        if cols > 0:
            self._view.set_show_right_margin(True)
            self._view.set_right_margin_position(cols)
        else:
            self._view.set_show_right_margin(False)

    def set_syntax_highlight(self, enabled: bool) -> None:
        if GtkSource is not None:
            self._buffer.set_highlight_syntax(enabled)

    def set_line_numbers(self, enabled: bool) -> None:
        if GtkSource is not None:
            self._view.set_show_line_numbers(enabled)

    def set_highlight_current_line(self, enabled: bool) -> None:
        if GtkSource is not None:
            self._view.set_highlight_current_line(enabled)

    def set_auto_indent(self, enabled: bool) -> None:
        if GtkSource is not None:
            self._view.set_auto_indent(enabled)

    def set_spaces_instead_of_tabs(self, enabled: bool) -> None:
        if GtkSource is not None:
            self._view.set_insert_spaces_instead_of_tabs(enabled)

    # ── The text ──────────────────────────────────────────────────────────────

    def get_text(self) -> str:
        """The whole document as it reads now."""
        return self.text.read()

    def deck(self) -> Deck:
        """The document as it reads now: its settings and its slides."""
        return self.text.deck()

    def get_cursor_offset(self) -> int:
        """Return the character offset of the insertion cursor in the buffer."""
        cursor = self._buffer.get_iter_at_mark(self._buffer.get_insert())
        return cursor.get_offset()

    def place_cursor_at_offset(self, offset: int) -> None:
        """Put the cursor *offset* characters in, or at the end if shorter."""
        offset = max(0, min(offset, self._buffer.get_char_count()))
        self._buffer.place_cursor(self._buffer.get_iter_at_offset(offset))

    @contextmanager
    def _unannounced(self):
        """
        Change the buffer without emitting "changed".

        A document being replaced is not an edit.  Whoever does it tells the
        settle clock (``SettleClock.document_replaced()``) instead.
        """
        self._buffer.handler_block_by_func(self._on_buffer_changed)
        try:
            yield
        finally:
            self._buffer.handler_unblock_by_func(self._on_buffer_changed)

    @contextmanager
    def _one_undo_step(self):
        self._buffer.begin_user_action()
        try:
            yield
        finally:
            # Even when the edit raises, or the buffer stays inside an action.
            self._buffer.end_user_action()

    def set_text(self, text: str) -> None:
        """Show another document, with the cursor at its start."""
        with self._unannounced():
            self._buffer.set_text(text)
            # GTK leaves it at the end, and the strip follows the cursor.
            self._buffer.place_cursor(self._buffer.get_start_iter())
        GLib.idle_add(self._on_blocks_moved)

    def set_text_as_user_action(self, text: str) -> None:
        """
        Make the document read *text*, as one undoable step.

        Only the part that differs is replaced, so the cursor stays with the
        words it is in.  Inside that part, it stays as far along.
        """
        old, buf = self.get_text(), self._buffer
        start = len(commonprefix([old, text]))
        same = len(commonprefix([old[start:][::-1], text[start:][::-1]]))
        end, new = len(old) - same, text[start:len(text) - same]
        cursor = self.get_cursor_offset()
        with self._unannounced(), self._one_undo_step():
            buf.delete(buf.get_iter_at_offset(start), buf.get_iter_at_offset(end))
            buf.insert(buf.get_iter_at_offset(start), new)
        if start < cursor < end:
            self.place_cursor_at_offset(min(cursor, start + len(new)))

    def apply_edit(self, start: int, end: int, text: str, cursor: int) -> None:
        """
        Replace characters *start*..*end* with *text* as one undoable step and
        put the cursor at *cursor* (an offset into the text as it reads after).

        Only that range is touched, so the rest of the buffer keeps its marks,
        its scroll position and its undo history; the caller reports the new
        text to the settle clock, as for ``set_text_as_user_action``.
        """
        buf = self._buffer
        with self._unannounced(), self._one_undo_step():
            if end > start:
                buf.delete(buf.get_iter_at_offset(start),
                           buf.get_iter_at_offset(end))
            if text:
                buf.insert(buf.get_iter_at_offset(start), text)
        self.place_cursor_at_offset(cursor)
        self._view.scroll_mark_onscreen(buf.get_insert())

    def undo(self) -> None:
        if self._buffer.get_can_undo():
            self._buffer.undo()
        self._view.grab_focus()

    def redo(self) -> None:
        if self._buffer.get_can_redo():
            self._buffer.redo()
        self._view.grab_focus()

    def connect_undo_notify(self, callback: Callable[[bool, bool], None]) -> None:
        """Call *callback* with (can undo, can redo) when either changes."""
        self._undo_changed = callback
        for signal in ("notify::can-undo", "notify::can-redo"):
            connect_call(self._buffer, signal, self._tell_undo)

    def _tell_undo(self) -> None:
        self._undo_changed(self._buffer.get_can_undo(),
                           self._buffer.get_can_redo())

    def _on_buffer_changed(self, _buffer) -> None:
        self.emit("changed", self.get_text())

    # ── The slides in it ──────────────────────────────────────────────────────

    def _on_blocks_moved(self, *_args) -> bool:
        """
        Find the slides again.  Also a one-shot idle callback.

        With no edit to go on, the wash is repainted only if it moved.
        """
        touched, self.tags.edited_lines = self.tags.edited_lines, None
        self.blocks.rescan(touched)
        return GLib.SOURCE_REMOVE

    def _on_cursor_moved(self, buffer, _location, mark) -> None:
        if mark is buffer.get_insert():
            self.blocks.mark()

    def _redraw_overlays(self) -> None:
        self._bands.queue_draw()
        self._folds.queue_draw()

    def rescan(self) -> None:
        """
        Re-tag the whole buffer.

        A keystroke re-tags the lines it touched, which is all it can see — a
        picture tag whose description runs on over several lines is only
        whole when read as a whole.  The settle clock calls this once the
        writer stops typing, so that is the one place it is allowed to cost
        the length of the document.
        """
        self.tags.retag()
        self.spelling.rescan()

    @property
    def spellcheck_available(self) -> bool:
        return self.spelling.available

    def set_fold_lines(self, lines: list[int | None] | None) -> None:
        """Mark where each slide runs out of room; None for one that fits."""
        self._folds.set_lines(lines)

    def set_focus_mode(self, enabled: bool) -> None:
        """Dim every slide but the one the cursor is in."""
        self.blocks.set_focus_mode(enabled)

    def get_focus_mode(self) -> bool:
        return self.blocks.get_focus_mode()

    def scroll_to_slide(self, slide_index: int) -> None:
        slides = self.deck().slides
        if not 0 <= slide_index < len(slides):
            return
        target_line = slides[slide_index].start_line

        ok, start_it = self._buffer.get_iter_at_line(target_line)
        if not ok:
            return
        # Place the cursor rather than selecting the slide.  A selection
        # would show which slide you are on, but one keystroke would replace
        # the lot; the wash shows it without putting the text at risk.
        self._buffer.place_cursor(start_it)
        self._view.scroll_to_iter(start_it, 0.05, True, 0.0, 0.0)
        self._view.grab_focus()

    def _on_slide_move_key(self, _ctrl, keyval, _keycode, state) -> bool:
        mods = state & Gtk.accelerator_get_default_mod_mask()
        if mods != Gdk.ModifierType.ALT_MASK:
            return False
        if keyval == Gdk.KEY_Up:
            self.emit("move-slide", -1)
            return True
        if keyval == Gdk.KEY_Down:
            self.emit("move-slide", 1)
            return True
        return False

    # ── Find ──────────────────────────────────────────────────────────────────

    def show_find(self) -> None:
        self._find_revealer.set_reveal_child(True)
        self._find_bar.open(replace=False)

    def show_find_replace(self) -> None:
        self._find_revealer.set_reveal_child(True)
        self._find_bar.open(replace=True)

    def hide_find(self) -> None:
        self._find_revealer.set_reveal_child(False)
        self._find_bar.clear()
        self._view.grab_focus()

    # ── Commands ──────────────────────────────────────────────────────────────

    def bold(self) -> None:
        self.actions.bold()

    def italic(self) -> None:
        self.actions.italic()

    def insert_link(self) -> None:
        self.actions.link()

    def insert_comment(self) -> None:
        self.actions.comment()

    def _open_table_popover(self) -> None:
        if self._table_popover is None:
            self._table_popover = TablePopover(self._table_btn, self.actions.table)
        self._table_popover.popup()

    # ── Pictures ──────────────────────────────────────────────────────────────

    def set_base_path(self, path: str | Path | None) -> None:
        """Say which file this is, so pictures can be put next to it."""
        self.folder.document = Path(path) if path else None

    def choose_image_to_insert(self) -> None:
        """Ask for a picture and insert it at the cursor."""
        self.pictures.choose()

    def paste_picture(self, png: bytes) -> str | None:
        """Save a pasted picture and insert its tag; returns its path."""
        return self.pictures.paste(png)

    def copy_into_assets(self, src: Path) -> str | None:
        """
        *src* copied into the deck's ``assets/`` folder, and the path to
        write for it, or None when the deck has no folder yet.
        """
        return self.folder.copy_in(src)

    def adopt_outside_pictures(self) -> int:
        """
        Copy a draft's pictures into the folder it was just saved in.

        One undo step.  Returns how many pictures were copied.
        """
        text, count = self.folder.adopt(self.get_text())
        if count:
            self.set_text_as_user_action(text)
        return count

    def set_image_context_callback(self, cb, edited=None) -> None:
        """
        Tell the window which picture the writer is on.

        Called with (attrs, description, place) when the cursor is on a line
        with an image tag, and (None, "", None) when it leaves one.  *place*
        is what :meth:`set_image_attrs` takes.  *edited* is called with
        (attrs, description) when that same tag is changed in the text.
        """
        self.picture.report, self.picture.edited = cb, edited

    def check_cursor_for_image(self, force: bool = False) -> None:
        """Report the picture the cursor is in, if that has changed."""
        self.picture.check(force)

    def _on_click(self, _gesture, n_press: int, _x, _y) -> None:
        if n_press == 1:        # a double-click is a word selection, not this
            self.picture.check(force=True)

    def set_image_attrs(self, place: Place, block: str) -> None:
        """Write *block* onto the image tag at *place*, as one edit."""
        with self._unannounced():
            wrote = self.picture.write_attrs(place, block)
        if wrote:
            self.emit("changed", self.get_text())

    def set_image_description(self, place: Place, words: str) -> bool:
        """Describe the picture at *place*; returns whether that changed it."""
        with self._unannounced():
            wrote = self.picture.write_description(place, words)
        if wrote:
            self.emit("changed", self.get_text())
        return wrote
