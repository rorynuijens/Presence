"""
pictures.py — Choosing, dropping and pasting pictures into the text.

Three ways to arrive and one way in: :meth:`Pictures.bring_in` decides what is
a picture, puts it next to the deck, and says why when it cannot.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from datetime import datetime
from pathlib import Path

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gio, GLib, GObject, Gtk

from ..app_utils import make_filter_store, picture_filter
from ..handlers import connect
from ..i18n import _
from ..session import pasted_dir
from ..slides.files import write_file
from .buffer_text import BufferText
from .image_files import DeckFolder, description_from, refusal

log = logging.getLogger(__name__)


def _path_of(gfile: Gio.File) -> Path:
    """Where *gfile* is; only a name, which cannot be read, if it is nowhere."""
    return Path(gfile.get_path() or gfile.get_basename() or "")


def _tag(src: Path, address: str) -> str:
    """
    The tag for *src*, described by its own name.

    That is a guess, but a better starting point than an empty description,
    and it is one word away from being right.
    """
    return f"![{description_from(src).strip()}]({address})"


class Pictures:
    """Puts a picture's tag in the text, and the picture next to the deck."""

    def __init__(self, view: Gtk.TextView, text: BufferText,
                 folder: DeckFolder, insert: Callable[[str], None],
                 notify: Callable[[str], None]) -> None:
        self._view   = view
        self._text   = text
        self._folder = folder
        # Writes at the cursor, and tells the writer something.
        self._insert = insert
        self._notify = notify
        self._active_file_dialog: Gtk.FileDialog | None = None

    def listen(self) -> None:
        """Take what is dropped on the view, and pictures pasted into it."""
        drop_target = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        connect(drop_target, "drop", self._on_drop)
        self._view.add_controller(drop_target)
        # Ctrl+V, and Paste in the context menu, both arrive here.
        connect(self._view, "paste-clipboard", self._on_paste_clipboard)

    # ── The one way in ────────────────────────────────────────────────────────

    def bring_in(self, sources: Iterable[Path]) -> list[tuple[Path, str]]:
        """
        Put each picture where the deck can use it, however it arrived.

        Returns the ones that worked, each with the address to write in the
        text.  For every other the writer is told why, one message per reason.
        """
        usable: list[tuple[Path, str]] = []
        refused: dict[str, list[str]] = {}
        for src in sources:
            address, problem = self._folder.place(src)
            if problem:
                refused.setdefault(problem, []).append(src.name)
            else:
                usable.append((src, address))
        for problem, names in refused.items():
            self._notify(refusal(problem, names, self._folder.document))
        return usable

    # ── From a file chooser ───────────────────────────────────────────────────

    def choose(self) -> None:
        """
        Ask for a picture and insert it at the cursor.

        There is nothing to configure on the way in — the slide arranges the
        picture from its own content — so the button opens the file chooser
        directly.
        """
        dialog = Gtk.FileDialog.new()
        dialog.set_title(_("Choose image"))
        dialog.set_filters(make_filter_store(picture_filter()))

        # Keep a strong reference: Gtk.FileDialog.open() is async and the
        # dialog would otherwise be collected before the callback fires.
        self._active_file_dialog = dialog

        def _on_done(dlg, result):
            self._active_file_dialog = None
            try:
                gfile = dlg.open_finish(result)
            except GLib.Error:
                return
            self.add(_path_of(gfile))

        dialog.open(self._view.get_root(), None, _on_done)

    def add(self, src: Path) -> None:
        """Insert a tag for the picture *src* at the cursor."""
        for _src, address in self.bring_in([src]):
            self._insert(_tag(src, address))

    # ── From the clipboard ────────────────────────────────────────────────────

    @staticmethod
    def _clipboard_has_picture(clipboard: Gdk.Clipboard) -> bool:
        """
        True when the clipboard holds a picture and no text.

        A screenshot tool puts only a picture there.  An office program
        that copies a chart often offers the same thing as text too, and
        then the writer most likely wants the text, so text wins.
        """
        formats = clipboard.get_formats()
        if formats.contain_gtype(GObject.TYPE_STRING):
            return False
        return formats.contain_gtype(Gdk.Texture)

    def _on_paste_clipboard(self, view) -> None:
        clipboard = view.get_clipboard()
        if not self._clipboard_has_picture(clipboard):
            return                      # ordinary text paste
        GObject.signal_stop_emission_by_name(view, "paste-clipboard")
        clipboard.read_texture_async(None, self._on_pasted_texture)

    def _on_pasted_texture(self, clipboard, result) -> None:
        try:
            texture = clipboard.read_texture_finish(result)
        except GLib.Error as exc:
            log.warning("Could not read the pasted picture: %s", exc)
            texture = None
        if texture is None:
            self._notify(_("The clipboard's picture could not be read."))
            return
        self.paste(texture.save_to_png_bytes().get_data())

    def paste(self, png: bytes) -> str | None:
        """
        Save a pasted picture and insert a tag for it at the cursor.

        The picture is named after the moment it was pasted.  A saved deck
        gets it in assets/, through the same copy that drag and drop uses,
        so it follows the same naming rules.  An unsaved draft has no
        folder yet, so the picture waits in Presence's own data folder
        (see session.pasted_dir()), and the first save copies it into
        assets/ like any other outside picture.

        The tag's description is left empty with the cursor inside it,
        ready for the writer to say what the picture shows.  Returns the
        path written into the tag, or None if the picture could not be
        saved.
        """
        stamp = datetime.now().strftime("%Y-%m-%d-%H%M%S")
        cache = pasted_dir()
        held = cache / f"pasted-{stamp}.png"
        try:
            cache.mkdir(parents=True, exist_ok=True)
            counter = 2
            while held.exists():
                held = cache / f"pasted-{stamp}-{counter}.png"
                counter += 1
            write_file(held, png)
        except OSError as exc:
            log.warning("Could not keep the pasted picture: %s", exc)
            self._notify(_("The pasted picture could not be saved."))
            return None

        placed = self.bring_in([held])
        # Only a draft goes on using it from here.
        if self._folder.document or not placed:
            held.unlink(missing_ok=True)
        if not placed:
            return None
        rel = placed[0][1]

        self._insert(f"![]({rel})")
        # Back up to just inside the empty brackets.
        cursor = self._text.buffer.get_iter_at_mark(self._text.buffer.get_insert())
        cursor.backward_chars(len(f"]({rel})"))
        self._text.buffer.place_cursor(cursor)
        return rel

    # ── Dropped on the text ───────────────────────────────────────────────────

    def _on_drop(self, _target, file_list, x: float, y: float) -> bool:
        inserted = [_tag(src, address) for src, address in
                    self.bring_in(map(_path_of, file_list.get_files()))]
        if not inserted:
            return False

        target = self._drop_target_iter(x, y)
        snippet = "\n\n" + "\n\n".join(inserted)
        # Leave a blank line after the image unless the document has one
        # already, so repeated drops do not stack up empty lines.
        after = target.copy()
        after.forward_char()
        if not (after.is_end() or after.ends_line()):
            snippet += "\n"

        self._text.buffer.begin_user_action()
        try:
            self._text.buffer.insert(target, snippet)
        finally:
            self._text.buffer.end_user_action()
        self._view.grab_focus()
        return True

    def _drop_target_iter(self, x, y) -> Gtk.TextIter:
        """
        Where a file dropped at (*x*, *y*) should be inserted.

        Dropping onto a place in the text means "put it here", so the drop
        position is used rather than wherever the cursor happens to be — which
        could be anywhere, including inside the frontmatter, and inserting
        there destroys it.

        Returns an iter at the end of the target line, so the image becomes
        its own paragraph rather than being spliced into a word.
        """
        it = None
        try:
            bx, by = self._view.window_to_buffer_coords(
                Gtk.TextWindowType.WIDGET, int(x), int(y)
            )
            ok, found = self._view.get_iter_at_location(bx, by)
            if ok:
                it = found
        except Exception:
            it = None
        if it is None:
            it = self._text.buffer.get_iter_at_mark(self._text.buffer.get_insert())

        line = max(it.get_line(), self._text.first_body_line())
        ok, target = self._text.buffer.get_iter_at_line(line)
        if not ok:
            target = self._text.buffer.get_end_iter()
        if not target.ends_line():
            target.forward_to_line_end()
        return target
