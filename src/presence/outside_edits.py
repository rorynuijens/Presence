"""
outside_edits.py — What happens when another program changes the document.

If the writer has no unsaved changes here, the new version is simply loaded
(and Ctrl+Z brings the old one back).  If they do, a banner says so and offers
Reload; and Save asks before writing over the other program's changes.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from .i18n import _

if TYPE_CHECKING:
    from .document_controller import DocumentController, DocumentHost


class OutsideEdits:
    """Looks at one window's file, and says or does what is needed."""

    def __init__(self, window: DocumentHost,
                 documents: DocumentController) -> None:
        self._win = window
        self._documents = documents

    def attach_banner(self, banner) -> None:
        """Take the banner that reports outside changes, and its one button."""
        self._documents.disk.attach_banner(banner, self._on_banner_button)

    def check(self, *_args) -> None:
        """
        Look at the file on disk, and act if another program changed it.

        Called when the file watch fires and whenever the window comes back
        into focus, because not every folder can be watched.
        """
        doc = self._documents
        if doc.packer.busy or not doc.disk.changed():
            return                      # what changed it may be this window
        name = doc.display_name
        if not doc.disk.exists():
            doc.disk.show_banner(
                _("“{name}” was deleted or moved by another program")
                .format(name=name), _("Save"))
        elif doc.modified:
            doc.disk.show_banner(
                _("“{name}” was changed by another program").format(name=name),
                _("Reload"))
        else:
            # Nothing here would be lost, so just show the newer version.
            self.reload()
            if not doc.disk.changed():        # else it could not be read
                self._win.show_toast(
                    _("“{name}” was changed by another program").format(name=name))

    def _on_banner_button(self) -> None:
        doc = self._documents
        if doc.disk.exists():
            self.reload()
        else:
            doc.save()                 # put the file back where it was

    def reload(self) -> None:
        """
        Replace the editor's text with the file on disk.

        For a Markdown file this is one undoable step, so Ctrl+Z gets the
        writer's own version back if Reload was the wrong choice.
        """
        win, doc = self._win, self._documents
        if doc.pres_path is not None:
            doc.open_pres_file(doc.pres_path, offer_theme=False)
            return
        path = doc.file_path
        if path is None:
            return
        read = doc.read_file(path)
        if read is None:
            return
        text, doc.stored = read
        cursor = win.editor.get_cursor_offset()
        win.editor.set_text_as_user_action(text)
        win.editor.place_cursor_at_offset(cursor)
        win.clock.document_replaced(text)
        doc.modified = False
        doc.recovery.forget()
        win.set_document_title(path.name)
        doc.disk.remember()
        win.builds.trigger()
