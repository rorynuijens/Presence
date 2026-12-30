"""
export_controller.py — Handing a deck to someone else.

Five formats leave the app: PDF, HTML, a folder of images, a handout, and
the script on its own.  They differ only in what they write, so the rest is
here once: ``_ask_save_path`` asks where, and ``_export`` does the work on a
thread and says how it went.

All but the script and the PDF with one page per slide are made from a build
that already matches the document, which is what
``BuildCoordinator.with_current_build()`` guarantees.  An export is a copy: no
build ever writes over it (build_file.py).
"""

from __future__ import annotations

import logging
import threading
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Protocol
from collections.abc import Callable, Sequence

import gi
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib

from .i18n import _, ngettext, said
from .app_utils import make_file_filter, open_on_desktop
from .build_file import without_mark
from .document_questions import ask_replace_images
from .file_dialogs import ask_for_folder, ask_where_to_save
from .memory import release_unused
from .model import parse_deck
from .slides.files import write_file
from .slides.script_export import MARKDOWN, PLAIN, script_of
from .unfinished import Unfinished

if TYPE_CHECKING:                       # imported for the annotations only
    from .build_coordinator import BuildCoordinator
    from .converter import Converter
    from .document_controller import DocumentController
    from .editor import Editor
    from .problem_list import MessageBanner
    from .slides.diagnostics import Problem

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
    messages:    MessageBanner
    export_busy: Callable[[bool], None]   # window._BusyIndicator

    def show_toast(self, message: str, timeout: int = ...,
                   button: str | None = ..., on_button=...) -> None: ...
    def show_error(self, message: str) -> None: ...

# Width, in pixels, of an exported slide image.  1920 is sharp on any normal
# screen without making a folder of PNGs unreasonable to move around.
IMAGE_EXPORT_WIDTH = 1920


class ExportController:
    """Owns the five export flows on behalf of :class:`MainWindow`."""

    def __init__(self, window: ExportHost) -> None:
        self._win = window
        #: What closing the window would leave half done.
        self.unfinished = Unfinished(window)

    # ── The one dialog ────────────────────────────────────────────────────────

    def _ask_save_path(
        self,
        title:        str,
        suffix:       str,
        filter_label: str,
        on_chosen:    Callable[[Path], None],
        initial_name: str,
    ) -> None:
        """
        Ask where to save, then call ``on_chosen(path)`` with a usable one.

        *suffix* is added when the writer did not type it.
        """
        display = self._win.documents.display_path
        ask_where_to_save(
            self._win, title, [make_file_filter(filter_label, f"*{suffix}")],
            suggested=display.with_name(initial_name) if display else initial_name,
            endings=(suffix,), on_chosen=on_chosen, on_error=self._win.show_toast)

    def _document_stem(self, fallback: str = "presentation") -> str:
        display = self._win.documents.display_path
        return display.stem if display else fallback

    # ── The one export ────────────────────────────────────────────────────────

    def _export(self, dest: Path, work: Callable[[], str | None],
                problems: Sequence[Problem] = ()) -> None:
        """
        Run *work*, which writes *dest*, on a thread, and say how it went.

        The Export button is busy meanwhile.  *work* returns what to say if
        there is more to it than that *dest* was exported.  Whatever it raises
        is the reason that it was not.  It may touch neither the window nor
        the editor, so what it needs from them is looked up before.

        *problems* are what is wrong with the deck, which whoever gets the
        file will see.  So the message counts them, and offers the list in
        place of the file.  *work* may still add to a list given here.
        """
        win = self._win
        win.export_busy(True)
        self.unfinished.begin(dest.name)

        def _run() -> None:
            message = error = None
            try:
                message = work()
            except Exception as exc:              # reported to the writer
                log.exception("Exporting %s failed", dest.name)
                error = (isinstance(exc, OSError) and exc.strerror) or said(exc)
            GLib.idle_add(_done, message, error)
            # *work* has returned, and with it went a deck's worth of layout.
            release_unused()

        def _done(message: str | None, error: str | None) -> bool:
            win.export_busy(False)
            self.unfinished.end(dest.name, failed=error is not None)
            if error is not None:
                win.show_toast(_("Could not export “{name}”: {error}").format(
                    name=dest.name, error=error), timeout=8)
                return GLib.SOURCE_REMOVE
            if problems:
                message = message or ngettext(
                    "Exported “{name}”. The presentation has {count} problem.",
                    "Exported “{name}”. The presentation has {count} problems.",
                    len(problems)).format(name=dest.name, count=len(problems))
            win.show_toast(
                message or _("Exported “{name}”").format(name=dest.name),
                timeout=8, button=_("Show…") if problems else _("Open"),
                on_button=lambda: (
                    win.messages.open_list(problems) if problems
                    else open_on_desktop(win, dest, win.show_error)))
            return GLib.SOURCE_REMOVE

        threading.Thread(target=_run, daemon=True).start()

    def _export_built(self, dest: Path,
                      write: Callable[[Path], None]) -> None:
        """
        Call *write* with *dest* once a build matches the document.

        It is not called if that build fails.
        """
        called = []

        def run() -> None:
            called.append(True)
            write(dest)

        def on_wait(waiting: bool) -> None:
            self._win.export_busy(waiting)
            if waiting:
                self.unfinished.begin(dest.name)
            else:
                # On idle, when what waited for the build has been called.
                GLib.idle_add(lambda: self.unfinished.end(
                    dest.name, failed=not called))

        self._win.builds.with_current_build(
            run, on_wait=on_wait)

    # ── PDF ───────────────────────────────────────────────────────────────────

    def export_pdf(self, *_args) -> None:
        """
        Export the deck as a PDF, asking about reveal steps if it has any.

        A slide that reveals in steps is presented as several pages.  That
        is right for the talk, but someone reading the PDF later usually
        wants each slide once.  So when the deck has steps, the writer
        chooses; when it has none, there is nothing to ask.
        """
        if self._deck_has_steps():
            self._ask_about_steps(
                _("Some slides show their content one piece at a time. The "
                  "PDF can have a page for every step, the way you will "
                  "present it, or show each slide once, complete."),
                _("One page per slide"), self._choose_pdf_path)
        else:
            self._choose_pdf_path(with_steps=True)

    def _deck_has_steps(self) -> bool:
        """True when any slide in the document reveals in more than one step."""
        return parse_deck(self._win.editor.get_text()).has_steps

    def _ask_about_steps(self, body: str, once: str,
                         on_chosen: Callable[[bool], None]) -> None:
        """
        Ask whether to export every step or each slide *once*.

        *body* says what that means for this format, and *on_chosen* is told
        whether to export the steps.
        """
        dialog = Adw.AlertDialog(heading=_("Export reveal steps?"), body=body)
        dialog.add_response("cancel", _("Cancel"))
        dialog.add_response("slides", once)
        dialog.add_response("steps",  _("Every step"))
        dialog.set_response_appearance("steps", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("steps")
        dialog.set_close_response("cancel")

        def _on_response(_dlg, response: str) -> None:
            if response in ("steps", "slides"):
                on_chosen(response == "steps")

        dialog.connect("response", _on_response)
        dialog.present(self._win)

    def _choose_pdf_path(self, with_steps: bool) -> None:
        self._ask_save_path(
            title=_("Export PDF"),
            suffix=".pdf",
            filter_label=_("PDF files"),
            initial_name=f"{self._document_stem()}.pdf",
            on_chosen=(partial(self._export_built, write=self.write_pdf)
                       if with_steps else self.write_slides_pdf),
        )

    def write_pdf(self, dest: Path) -> None:
        """Copy the built PDF, which has a page for every step, to *dest*."""
        pdf = self._read_built_pdf()
        if pdf is not None:
            self._export(dest, lambda: write_file(dest, without_mark(pdf)),
                         self._win.builds.problems)

    def write_slides_pdf(self, dest: Path) -> None:
        """
        Write each slide once, complete, to *dest*.

        This is a separate render, not the build: the build keeps its page
        for every step, because that is what Present shows.
        """
        win = self._win
        converter = win.converter
        deck = (win.editor.get_text(), win.documents.base_dir,
                converter.allowed_sites)
        problems: list[Problem] = []

        def _work() -> None:
            pdf, found = converter.slides_pdf(*deck)
            write_file(dest, pdf)
            problems.extend(found)

        self._export(dest, _work, problems)

    # ── HTML ──────────────────────────────────────────────────────────────────

    def export_html(self, *_args) -> None:
        """
        Save the deck as one web page, asking about reveal steps if it has any.

        The page shows all slides below each other, so a slide with steps is
        there several times.
        """
        if self._deck_has_steps():
            self._ask_about_steps(
                _("Some slides show their content one piece at a time. The "
                  "web page can repeat such a slide for every step, or show "
                  "each slide once, complete."),
                _("Each slide once"), self._choose_html_path)
        else:
            self._choose_html_path(with_steps=True)

    def _choose_html_path(self, with_steps: bool) -> None:
        self._ask_save_path(
            title=_("Export HTML"),
            suffix=".html",
            filter_label=_("HTML files"),
            initial_name=f"{self._document_stem()}.html",
            on_chosen=partial(
                self._export_built,
                write=partial(self.write_html, with_steps=with_steps)),
        )

    def write_html(self, dest: Path, with_steps: bool = True) -> None:
        """
        Write the built page to *dest* with its pictures and fonts inside it.

        The build's own page points at files on this machine, which is no
        use to whoever the export is for, so each is put in as a data URI,
        read under the deck's source policy (slides/self_contained.py).

        Without *with_steps* each slide is there once, which the build's page
        cannot say, so it is written again.
        """
        from urllib.parse import urlparse
        from urllib.request import url2pathname

        win = self._win
        converter = win.converter
        built = (Path(url2pathname(urlparse(win.builds.html_uri).path))
                 if with_steps else None)
        text = win.builds.built_text or ""
        base_dir = win.documents.base_dir

        def _work() -> str | None:
            page, kept = converter.self_contained_html(built, text, base_dir)
            write_file(dest, page)
            if not kept:
                return None
            return ngettext(
                "Exported “{name}”, but {count} file could not be included",
                "Exported “{name}”, but {count} files could not be included",
                len(kept)).format(name=dest.name, count=len(kept))

        self._export(dest, _work, win.builds.problems)

    # ── Images ────────────────────────────────────────────────────────────────

    def export_images(self, *_args) -> None:
        """Export each slide as a full-resolution PNG into a chosen folder."""
        ask_for_folder(
            self._win, _("Choose export folder"),
            lambda folder: self._export_built(folder, self.write_images))

    def write_images(self, folder: Path) -> None:
        """
        Draw each slide into *folder*, one at a time, asking first when that
        would replace a file.

        Each is written before the next is drawn, so a long deck takes no
        more memory than a short one.
        """
        from .slides.thumbnails_render import PdfPages

        pdf = self._read_built_pdf()
        if pdf is None:
            return
        stem  = self._document_stem("slide")
        pages = self._slide_pages()
        wanted = range(PdfPages(pdf).n_pages) if pages is None else pages
        # As many digits as the last one needs, so that they sort in order.
        digits = max(2, len(str(len(wanted))))
        files = [folder / f"{stem}_{number:0{digits}d}.png"
                 for number in range(1, len(wanted) + 1)]

        def _work() -> str:
            built = PdfPages(pdf)
            missed = []
            for number, (page, file) in enumerate(zip(wanted, files), start=1):
                png = built.render(page, IMAGE_EXPORT_WIDTH)
                if png is None:
                    missed.append(str(number))
                    continue
                write_file(file, png, sync=False)
            count = len(wanted) - len(missed)
            if not count:
                raise RuntimeError(_("no slide could be drawn"))
            if missed:
                # Translators: {slides} is one or more slide numbers: "2, 5".
                return _("Exported to “{folder}”, but could not draw slide "
                         "{slides}").format(folder=folder.name,
                                            slides=", ".join(missed))
            return ngettext("Exported {count} image to “{folder}”",
                            "Exported {count} images to “{folder}”",
                            count).format(count=count, folder=folder.name)

        export = partial(self._export, folder, _work, self._win.builds.problems)
        taken = sum(file.exists() for file in files)
        if taken:
            begun = self.unfinished
            begun.begin(folder.name)

            def answered(replace: bool) -> None:
                if replace:
                    export()
                begun.end(folder.name, failed=not replace)

            ask_replace_images(self._win, taken, folder.name,
                               lambda: answered(True), lambda: answered(False))
        else:
            export()

    # ── Handout ───────────────────────────────────────────────────────────────

    def export_handout(self, *_args) -> None:
        """Export the talk as a document: each slide with its script."""
        self._ask_save_path(
            title=_("Export handout"),
            suffix=".pdf",
            filter_label=_("PDF files"),
            initial_name=f"{self._document_stem()}-handout.pdf",
            on_chosen=partial(self._export_built, write=self.write_handout),
        )

    def write_handout(self, dest: Path) -> None:
        """
        Write the document of slide pictures and their script to *dest*.

        The pictures are the ones the build drew for the strip, which are
        sharp enough for paper.
        """
        win = self._win
        meta = parse_deck(win.editor.get_text()).meta
        slide_info = list(win.builds.slide_info)
        pngs = list(win.builds.thumbnails)

        def _work() -> None:
            from .slides.handout import build_handout
            write_file(dest, build_handout(slide_info, pngs, meta))

        self._export(dest, _work, win.builds.problems)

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
        deck = parse_deck(self._win.editor.get_text())
        text = script_of(deck, form, fallback_title=self._document_stem("Script"))
        self._export(dest, lambda: write_file(dest, text))

    # ── Shared ────────────────────────────────────────────────────────────────

    def _slide_pages(self) -> list[int] | None:
        """
        The PDF page of each slide of the talk, as the last build measured it.

        None when the build predates the mapping, in which case the
        rasterizers fall back to one page per slide.
        """
        pages = [info.get("page_index") for info in self._win.builds.slide_info
                 if not info.get("skipped")]
        return pages if pages and all(p is not None for p in pages) else None

    def _read_built_pdf(self) -> bytes | None:
        """
        The current build's PDF, or None after saying why it cannot be read.

        Read before the export's thread starts, so that the next build cannot
        swap it for a PDF with other pages.
        """
        path = self._win.builds.built_pdf
        assert path is not None         # what with_current_build() is for
        try:
            return path.read_bytes()
        except OSError as e:
            self._win.show_toast(
                _("Could not read the built PDF: {error}").format(error=e))
            self.unfinished.fail()
            return None
