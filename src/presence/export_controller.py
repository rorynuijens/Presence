"""
export_controller.py — Handing a deck to someone else.

Five formats leave the app: PDF, HTML, a folder of images, a handout, and
the script on its own.  They differ only in what they write; the way they ask where to write it is
the same five steps every time — put up a file dialog, take the answer,
default the suffix, refuse a directory that cannot be written, then act.
``_ask_save_path`` is those five steps, once, so each format is left saying
only the thing that makes it different.

Exporting a PDF re-points the build at the chosen path and converts, because
the PDF *is* the build's own output.  HTML, images and the handout are made
from a build that already matches the document, which is what
``BuildCoordinator.with_current_build()`` guarantees.  The script needs no
build at all: it is read straight off the text being edited.
"""

from __future__ import annotations

import logging
import os
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Protocol
from collections.abc import Callable

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw, Gio, GLib

from .i18n import _, ngettext
from .app_utils import make_file_filter, make_filter_store
from .model import parse_deck
from .slides.files import write_file
from .slides.script_export import MARKDOWN, PLAIN, script_of

if TYPE_CHECKING:                       # imported for the annotations only
    from .build_coordinator import BuildCoordinator
    from .converter import Converter
    from .document_controller import DocumentController
    from .editor import Editor

log = logging.getLogger(__name__)


class ExportHost(Protocol):
    """
    What this class needs from the window it belongs to.

    Written down so it can be checked, and so it cannot quietly grow — see
    :class:`build_coordinator.BuildHost`.  Also a Gtk.Window, since the save
    choosers are parented on it.
    """

    editor:      Editor
    documents:   DocumentController
    builds:      BuildCoordinator
    converter:   Converter
    export_busy: Callable[[bool], None]   # window._BusyIndicator

    def show_toast(self, message: str, timeout: int = ...) -> None: ...
    def show_error(self, message: str) -> None: ...
    def hold_file_dialog(self, dialog: Gtk.FileDialog | None) -> None: ...

# Width, in pixels, of an exported slide image.  1920 is sharp on any normal
# screen without making a folder of PNGs unreasonable to move around.
IMAGE_EXPORT_WIDTH = 1920

# A handout is read at arm's length rather than projected, so its pictures
# need far less resolution than an exported image does.
HANDOUT_IMAGE_WIDTH = 1000


class ExportController:
    """Owns the five export flows on behalf of :class:`MainWindow`."""

    def __init__(self, window: ExportHost) -> None:
        self._win = window

    # ── The one dialog ────────────────────────────────────────────────────────

    def _ask_save_path(
        self,
        title:        str,
        suffix:       str,
        filter_label: str,
        on_chosen,
        initial_name: str | None = None,
        initial_file: Path | None = None,
        transient:    bool = True,
    ) -> None:
        """
        Ask where to save, then call ``on_chosen(path)`` with a usable one.

        *suffix* is appended when the writer did not type one.  A destination
        whose directory cannot be written is reported and *on_chosen* is not
        called — better to say so now than to fail after a build.

        *transient* picks how that refusal is reported: PDF export surfaces it
        in the error banner because the export is the build, while the others
        are one-shot actions and get a toast.
        """
        win = self._win
        dialog = Gtk.FileDialog()
        dialog.set_title(title)

        if initial_name:
            dialog.set_initial_name(initial_name)
        if initial_file is not None:
            dialog.set_initial_file(Gio.File.new_for_path(str(initial_file)))
        folder = self._initial_folder()
        if folder is not None and initial_file is None:
            dialog.set_initial_folder(Gio.File.new_for_path(str(folder)))

        dialog.set_filters(make_filter_store(
            make_file_filter(filter_label, f"*{suffix}")
        ))

        def _response(dlg, result) -> None:
            win.hold_file_dialog(None)
            try:
                gfile = dlg.save_finish(result)
            except GLib.Error:
                return                      # the writer cancelled
            path_str = gfile.get_path()
            if not path_str:
                return
            path = Path(path_str)
            if not path.suffix:
                path = path.with_suffix(suffix)
            if not os.access(path.parent, os.W_OK):
                message = _("Cannot write to '{parent}' — permission denied.").format(
                    parent=path.parent)
                if transient:
                    win.show_toast(message)
                else:
                    win.show_error(message)
                return
            on_chosen(path)

        win.hold_file_dialog(dialog)
        dialog.save(win, None, _response)

    def _initial_folder(self) -> Path | None:
        """Where the dialog should open: beside the document being written."""
        display = self._win.documents.display_path
        return display.parent if display else None

    def _document_stem(self, fallback: str = "presentation") -> str:
        display = self._win.documents.display_path
        return display.stem if display else fallback

    # ── PDF ───────────────────────────────────────────────────────────────────

    def export_pdf(self, *_) -> None:
        """
        Export the deck as a PDF, asking about reveal steps if it has any.

        A slide that reveals in steps is presented as several pages.  That
        is right for the talk, but someone reading the PDF later usually
        wants each slide once.  So when the deck has steps, the writer
        chooses; when it has none, there is nothing to ask.
        """
        if self._deck_has_steps():
            self._ask_about_steps()
        else:
            self._choose_pdf_path(with_steps=True)

    def _deck_has_steps(self) -> bool:
        """True when any slide in the document reveals in more than one step."""
        return parse_deck(self._win.editor.get_text()).has_steps

    def _ask_about_steps(self) -> None:
        dialog = Adw.AlertDialog(
            heading=_("Export reveal steps?"),
            body=(_("Some slides show their content one piece at a time. The "
                  "PDF can have a page for every step, the way you will "
                  "present it, or show each slide once, complete.")),
        )
        dialog.add_response("cancel", _("Cancel"))
        dialog.add_response("slides", _("One page per slide"))
        dialog.add_response("steps",  _("Every step"))
        dialog.set_response_appearance("steps", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("steps")
        dialog.set_close_response("cancel")

        def _on_response(_dlg, response: str) -> None:
            if response in ("steps", "slides"):
                self._choose_pdf_path(with_steps=(response == "steps"))

        dialog.connect("response", _on_response)
        dialog.present(self._win)

    def _choose_pdf_path(self, with_steps: bool) -> None:
        docs = self._win.documents
        self._ask_save_path(
            title=_("Export PDF"),
            suffix=".pdf",
            filter_label=_("PDF files"),
            initial_name=(docs.pres_path.stem + ".pdf") if docs.pres_path else None,
            initial_file=(docs.output_path
                          if not docs.pres_path and docs.output_path else None),
            transient=False,
            on_chosen=self._write_pdf if with_steps else self._write_slides_pdf,
        )

    def _write_slides_pdf(self, path: Path) -> None:
        """
        Write each slide once, complete, to *path*.

        This is a separate render, not the build: the build keeps its page
        for every step, because that is what Present shows.
        """
        win = self._win
        win.export_busy(True)

        def _done(error) -> bool:
            win.export_busy(False)
            if error is None:
                win.show_toast(_("PDF exported → {name}").format(name=path.name))
            else:
                win.show_toast(_("Could not export the PDF: {error}").format(error=error))
            return GLib.SOURCE_REMOVE

        win.converter.export_slides_pdf_async(
            win.editor.get_text(), win.documents.base_dir, path, _done)

    def _write_pdf(self, path: Path) -> None:
        # The PDF is the build's own output, so exporting one is just building
        # somewhere else.
        win = self._win
        win.documents.output_path = path
        win.builds.build_for_export(
            lambda: win.show_toast(_("PDF exported → {name}").format(name=path.name))
        )

    # ── HTML ──────────────────────────────────────────────────────────────────

    def export_html(self, *_args) -> None:
        """Save a self-contained copy of the generated HTML file."""
        win  = self._win
        docs = win.documents
        self._ask_save_path(
            title=_("Export HTML"),
            suffix=".html",
            filter_label=_("HTML files"),
            initial_name=(docs.pres_path.stem + ".html") if docs.pres_path else None,
            initial_file=(docs.output_path.with_suffix(".html")
                          if not docs.pres_path and docs.output_path else None),
            on_chosen=lambda dest: win.builds.with_current_build(
                lambda: self._copy_built_html(dest), on_wait=win.export_busy
            ),
        )

    def _copy_built_html(self, dest: Path) -> None:
        """
        Write the built page to *dest* with its pictures and fonts inside it.

        The build's own page points at files on this machine, which is no
        use to whoever the export is for, so each is put in as a data URI,
        read under the deck's source policy (slides/self_contained.py).  On
        a thread, because a deck of photographs is megabytes to encode.
        """
        from urllib.parse import urlparse
        from urllib.request import url2pathname

        win = self._win
        src_path = Path(url2pathname(urlparse(win.builds.html_uri).path))
        text = win.builds.built_text or ""
        base_dir = win.documents.base_dir
        win.export_busy(True)

        def _done(kept: list[str] | None, error: str | None) -> bool:
            win.export_busy(False)
            if error is not None:
                win.show_toast(_("Could not export HTML: {error}").format(error=error))
            elif kept:
                win.show_toast(
                    ngettext("HTML exported → {name}, but {count} file could not be included",
                             "HTML exported → {name}, but {count} files could not be included",
                             len(kept))
                    .format(name=dest.name, count=len(kept)))
            else:
                win.show_toast(_("HTML exported → {name}").format(name=dest.name))
            return False

        def _write() -> None:
            try:
                page, kept = win.converter.self_contained_html(
                    src_path, text, base_dir)
                write_file(dest, page)
            except OSError as exc:
                GLib.idle_add(_done, None, str(exc))
                return
            GLib.idle_add(_done, kept, None)

        threading.Thread(target=_write, daemon=True).start()

    # ── Images ────────────────────────────────────────────────────────────────

    def export_images(self, *_args) -> None:
        """Export each slide as a full-resolution PNG into a chosen folder."""
        win = self._win
        dialog = Gtk.FileDialog()
        dialog.set_title(_("Choose export folder"))

        def _response(dlg, result) -> None:
            win.hold_file_dialog(None)
            try:
                gfile = dlg.select_folder_finish(result)
            except GLib.Error:
                return
            path_str = gfile.get_path()
            if not path_str:
                return
            folder = Path(path_str)
            if not folder.is_dir():
                return
            win.builds.with_current_build(
                lambda: self.render_slide_images(folder),
                on_wait=win.export_busy,
            )

        win.hold_file_dialog(dialog)
        dialog.select_folder(win, None, _response)

    def render_slide_images(self, folder: Path) -> None:
        from .slides.thumbnails_render import render_slides_hires

        win = self._win
        pdf_bytes = self._read_built_pdf(_("No PDF found — convert first."))
        if pdf_bytes is None:
            return

        stem = self._document_stem("slide")
        pages = self._slide_pages()

        # Rasterising a whole deck is seconds of work, so it runs off the
        # main thread and reports back on it — with the Export button held
        # busy meanwhile, since the build it waited for has already let go.
        win.export_busy(True)

        def _render() -> None:
            slides = render_slides_hires(pdf_bytes, width_px=IMAGE_EXPORT_WIDTH,
                                         pages=pages)
            GLib.idle_add(_on_done, slides)

        def _on_done(slides: list) -> bool:
            saved = 0
            for i, png in enumerate(slides):
                if not png:
                    continue
                try:
                    write_file(folder / f"{stem}_{i + 1:02d}.png", png, sync=False)
                    saved += 1
                except OSError as e:
                    log.warning("Could not write slide PNG: %s", e)
            win.show_toast(
                ngettext("{count} image exported → {folder}/",
                         "{count} images exported → {folder}/", saved)
                .format(count=saved, folder=folder.name)
            )
            win.export_busy(False)
            return GLib.SOURCE_REMOVE

        threading.Thread(target=_render, daemon=True).start()

    # ── Handout ───────────────────────────────────────────────────────────────

    def export_handout(self, *_args) -> None:
        """Export the talk as a document: each slide with its script."""
        win = self._win
        self._ask_save_path(
            title=_("Export handout"),
            suffix=".pdf",
            filter_label=_("PDF files"),
            initial_name=f"{self._document_stem()}-handout.pdf",
            # A handout is made of slide pictures, so it needs a build that
            # matches the document just as much as any other export does.
            on_chosen=lambda dest: win.builds.with_current_build(
                lambda: self.write_handout(dest), on_wait=win.export_busy
            ),
        )

    def write_handout(self, dest: Path) -> None:
        win = self._win
        pdf_bytes = self._read_built_pdf(_("No build to make a handout from."))
        if pdf_bytes is None:
            return

        meta = parse_deck(win.editor.get_text()).meta
        slide_info = list(win.builds.slide_info)
        pages = self._slide_pages()
        win.export_busy(True)

        def _render() -> None:
            try:
                from .slides.thumbnails_render import render_slides_hires
                from .slides.handout import build_handout_html
                from .slides.sources import SourcePolicy
                import weasyprint

                pngs = render_slides_hires(pdf_bytes, width_px=HANDOUT_IMAGE_WIDTH,
                                           pages=pages)
                html = build_handout_html(slide_info, pngs, meta)
                # Every picture in a handout is already inside the page as
                # data, so it has no reason to load anything else.
                data = weasyprint.HTML(
                    string=html,
                    url_fetcher=SourcePolicy.data_only().fetcher(),
                ).write_pdf(pdf_tags=True)
            except Exception as exc:
                log.exception("Handout export failed")
                GLib.idle_add(_failed, str(exc))
                return
            GLib.idle_add(_done, data)

        def _done(data: bytes) -> bool:
            try:
                write_file(dest, data)
                win.show_toast(_("Handout exported → {name}").format(name=dest.name))
            except OSError as e:
                win.show_toast(_("Could not write the handout: {error}").format(error=e))
            win.export_busy(False)
            return GLib.SOURCE_REMOVE

        def _failed(message: str) -> bool:
            win.show_toast(_("Could not build the handout: {message}").format(message=message))
            win.export_busy(False)
            return GLib.SOURCE_REMOVE

        threading.Thread(target=_render, daemon=True).start()

    # ── Script ────────────────────────────────────────────────────────────────

    def export_script(self, *_args) -> None:
        """
        Export the speaker notes on their own, as Markdown or plain text.

        Asks which first: the file chooser cannot say which file type the
        writer picked, and a name typed without its ending would otherwise
        decide it by accident.
        """
        dialog = Adw.AlertDialog(
            heading=_("Export the script as"),
            body=(_("Your speaker notes, with each slide's title above them. "
                  "Markdown keeps your formatting; plain text takes it out, "
                  "for apps that do not read Markdown.")),
        )
        dialog.add_response("cancel", _("Cancel"))
        dialog.add_response(PLAIN, _("Plain text"))
        dialog.add_response(MARKDOWN, _("Markdown"))
        dialog.set_response_appearance(MARKDOWN, Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response(MARKDOWN)
        dialog.set_close_response("cancel")

        def _on_response(_dlg, response: str) -> None:
            if response in (MARKDOWN, PLAIN):
                self._choose_script_path(response)

        dialog.connect("response", _on_response)
        dialog.present(self._win)

    def _choose_script_path(self, form: str) -> None:
        suffix = ".md" if form == MARKDOWN else ".txt"
        self._ask_save_path(
            title=_("Export script"),
            suffix=suffix,
            filter_label=_("Markdown files") if form == MARKDOWN else _("Text files"),
            initial_name=f"{self._document_stem()}-script{suffix}",
            on_chosen=lambda dest: self.write_script(dest, form),
        )

    def write_script(self, dest: Path, form: str) -> None:
        """Write the script of the text in the editor to *dest*."""
        win = self._win
        deck = parse_deck(win.editor.get_text())
        text = script_of(deck, form, fallback_title=self._document_stem("Script"))
        try:
            write_file(dest, text)
        except OSError as e:
            win.show_toast(_("Could not export the script: {error}").format(error=e.strerror or e))
            return
        win.show_toast(_("Script exported → {name}").format(name=dest.name))

    # ── Shared ────────────────────────────────────────────────────────────────

    def _slide_pages(self) -> list[int] | None:
        """
        The PDF page each slide starts on, as the last build measured it.

        None when the build predates the mapping, in which case the
        rasterizers fall back to one page per slide.
        """
        pages = [info.get("page_index") for info in self._win.builds.slide_info]
        return pages if pages and all(p is not None for p in pages) else None

    def _read_built_pdf(self, missing_message: str) -> bytes | None:
        """
        The bytes of the current build, or None with the reason toasted.

        Three of the four exports are made out of the built PDF rather than
        out of the Markdown, so they all need this and all fail the same way.
        """
        win = self._win
        pdf_path = win.documents.output_path
        if pdf_path is None or not pdf_path.exists():
            win.show_toast(missing_message)
            return None
        try:
            return pdf_path.read_bytes()
        except OSError as e:
            win.show_toast(_("Could not read the built PDF: {error}").format(error=e))
            return None
