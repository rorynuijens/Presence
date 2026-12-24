"""
pictures.py — Choosing, dropping and pasting pictures into the text.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gio, GLib, GObject, Gtk

from ..i18n import _
from ..session import pasted_dir
from ..slides.files import write_file
from .buffer_text import BufferText
from .image_files import (IMAGE_EXTS, UNSAFE_IN_SRC, DeckFolder,
                          description_from, is_portal_path, name_list)

log = logging.getLogger(__name__)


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
        drop_target.connect("drop",   self._on_drop)
        drop_target.connect("motion", self._on_drop_motion)
        self._view.add_controller(drop_target)
        # Ctrl+V, and Paste in the context menu, both arrive here.
        self._view.connect("paste-clipboard", self._on_paste_clipboard)

    # ── From a file chooser ───────────────────────────────────────────────────

    def choose(self) -> None:
        """
        Ask for an image file and insert it at the cursor.

        There is nothing to configure on the way in — the slide arranges the
        picture from its own content — so the button opens the file chooser
        directly.

        The file's own name becomes the description. It is a guess, but a
        better starting point than an empty alt, and it is one word away
        from being right.
        """
        dialog = Gtk.FileDialog.new()
        dialog.set_title(_("Choose image"))
        img_filter = Gtk.FileFilter()
        img_filter.set_name("Images")
        for ext in sorted(IMAGE_EXTS):
            img_filter.add_pattern(f"*{ext}")
        store = Gio.ListStore.new(Gtk.FileFilter)
        store.append(img_filter)
        dialog.set_filters(store)

        # Keep a strong reference: Gtk.FileDialog.open() is async and the
        # dialog would otherwise be collected before the callback fires.
        self._active_file_dialog = dialog

        def _on_done(dlg, result):
            self._active_file_dialog = None
            try:
                gfile = dlg.open_finish(result)
            except GLib.Error:
                return
            path = gfile.get_path() or gfile.get_uri()
            if not path:
                return
            desc = description_from(Path(path)).strip()
            self.add(desc, path)

        dialog.open(self._view.get_root(), None, _on_done)

    def add(self, alt: str, rel_path: str) -> None:
        """Insert a tag for *rel_path*, copied next to the deck if it can be."""
        src = Path(rel_path)
        if src.is_absolute() and src.exists():
            copied = self._folder.copy_in(src)
            refusal = self._why_not(src) if copied is None else ""
            if refusal:
                self._notify(refusal)
                return
            rel_path = copied or rel_path
        self._insert(f"![{alt}]({rel_path})")

    def _why_not(self, src: Path) -> str:
        """Why *src*, which could not be copied, cannot be linked to either."""
        if self._folder.why_failed(src) == "document":
            return self._folder.cannot_write()
        if is_portal_path(src):
            # The chooser handed back a document-portal path, which is this
            # run's alone: written into the document it would work until the
            # app is closed and be broken when the deck is next opened.
            return _("Presence could not copy '{name}' next to the presentation, and "
                     "the picture's own location is temporary, so a link to it would "
                     "not survive. Save the presentation into Documents, Pictures, "
                     "Downloads or Desktop and add the picture again."
                     ).format(name=src.name)
        if UNSAFE_IN_SRC.search(str(src)):
            # The path cannot be written into a slide as it stands and there
            # is nowhere to put a copy.  A tag that renders nothing is worse
            # than saying why.
            return _("'{name}' cannot be linked from an unsaved presentation because "
                     "of the spaces or brackets in its name. Save the presentation "
                     "first and Presence will copy the picture next to it."
                     ).format(name=src.name)
        return ""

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

        if self._folder.document:
            rel = self._folder.copy_in(held)
            held.unlink(missing_ok=True)
            if rel is None:
                self._notify(self._folder.cannot_write())
                return None
        elif UNSAFE_IN_SRC.search(str(held)):
            held.unlink(missing_ok=True)
            self._notify(_("Save the presentation first, then paste the picture "
                           "again. Presence will put it next to the presentation."))
            return None
        else:
            rel = str(held)

        self._insert(f"![]({rel})")
        # Back up to just inside the empty brackets.
        cursor = self._text.buffer.get_iter_at_mark(self._text.buffer.get_insert())
        cursor.backward_chars(len(f"]({rel})"))
        self._text.buffer.place_cursor(cursor)
        return rel

    # ── Dropped on the text ───────────────────────────────────────────────────

    def _on_drop_motion(self, target, _x, _y) -> Gdk.DragAction:
        files = target.get_value()
        if files is not None:
            for gfile in files.get_files():
                p = Path(gfile.get_path() or "")
                if p.suffix.lower() in IMAGE_EXTS:
                    return Gdk.DragAction.COPY
            return 0
        return Gdk.DragAction.COPY

    def _on_drop(self, _target, file_list, x: float, y: float) -> bool:
        files = file_list.get_files()
        if not files:
            return False
        inserted   = []
        unreadable = []
        unsafe     = []
        nowhere    = False
        for gfile in files:
            path_str = gfile.get_path()
            if not path_str:
                continue
            src    = Path(path_str)
            suffix = src.suffix.lower()
            if suffix not in IMAGE_EXTS:
                continue
            if self._folder.document:
                rel = self._folder.copy_in(src)
                if rel is None:
                    # Two different failures, with different remedies.
                    # Under Flatpak the usual cause is not the picture at
                    # all: the document sits somewhere an assets folder
                    # cannot be created, so every picture fails, and the
                    # message must send the writer to that folder.
                    if self._folder.why_failed(src) == "document":
                        nowhere = True
                    else:
                        unreadable.append(src.name)
                    continue
            elif UNSAFE_IN_SRC.search(str(src)):
                # Nowhere to copy to, and the path cannot be written into a
                # slide as it stands.
                unsafe.append(src.name)
                continue
            else:
                rel = str(src)
            alt = description_from(src)
            inserted.append(f"![{alt}]({rel})")

        if nowhere:
            self._notify(self._folder.cannot_write())
        if unreadable:
            self._notify(
                _("Could not read {names}. Presence may not have permission "
                  "to open files in that folder.").format(
                      names=name_list(unreadable)))
        if unsafe:
            self._notify(
                _("Could not add {names} to an unsaved presentation because "
                  "of the spaces or brackets in the name. Save the presentation "
                  "first and Presence will copy them next to it.").format(
                      names=name_list(unsafe)))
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
