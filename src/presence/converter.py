"""
converter.py — Bridge between the GTK UI and the md_to_slides library.

One engine, two speeds
----------------------
Everything the writer, the room and the reader see is laid out by WeasyPrint,
so the strip, the slideshow, the thumbnails and the PDF are the same picture.
What differs is only how much of the document each pass covers:

*  ``render_slide_async()`` — Markdown → HTML → PDF → PNG for a single slide.
   Tens of milliseconds for text, a few hundred for a gallery; runs on a
   background thread and drives the strip's live row and the fold marker.
*  ``convert()``            — the whole deck → HTML → PDF → thumbnail bitmaps.
   Seconds, background thread, drives the sidebar, export and presenter.

Both take the document as *text*, and both share the theme/CSS resolution
in ``slides/render_context.py``, which is cached so no pass rebuilds a stylesheet it
already has.  Taking text means no build has to put the buffer on disk
first, so Present and the exports never save the writer's document without
being asked.
"""
from __future__ import annotations

import dataclasses
import logging
import os
import tempfile
import threading
import time
from pathlib import Path

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import GLib, GObject

try:
    import weasyprint as _weasyprint
except ImportError:
    _weasyprint = None  # type: ignore[assignment]

from .memory import release_unused
from .model import parse_deck
from .slides import guide
from .slides.html import deck_to_html
from .slides.live import LiveRenderer
from .slides.theme_loader import theme_roots
from .slides.sources import SourcePolicy, wants_remote_images
from .slides.web import named_sites
from .slides.self_contained import self_contained
from .slides.files import write_file
from .slides.frontmatter import parse_frontmatter
from .slides.pagination import page_the_deck
from .slides.render_context import (AppDefaults, RenderContext,
                                    RenderContexts)
from .slides.diagnostics import build_problems, describe_failure
from .slides.thumbnails_render import render_thumbnails

log = logging.getLogger(__name__)


@dataclasses.dataclass(frozen=True)
class SlideFrame:
    """One slide laid out by WeasyPrint and rasterized, ready for the strip."""
    png:        bytes
    fold_line:  int | None
    index:      int
    n_slides:   int
    width:      int
    height:     int


class Converter(GObject.Object):
    __gsignals__ = {
        "conversion-started": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "conversion-complete": (
            GObject.SignalFlags.RUN_FIRST, None,
            (int, float, str, str),
        ),
        "conversion-failed": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
    }

    def __init__(
        self,
        theme:     str       = "light",
        ratio:     str       = "16:9",
        logo_path: Path | None = None,
        logo_scale: float = 1.0,
    ) -> None:
        super().__init__()
        self.theme     = theme
        self.ratio     = ratio
        self.logo_path = logo_path
        # How tall the logo is drawn, as a multiple of the theme's height
        # for it (the panel's size slider).
        self.logo_scale = logo_scale
        # The web sites this document may load pictures from.  WebPictures
        # keeps it; each render takes it as it is when it is asked for.
        self.allowed_sites: frozenset[str] = frozenset()

        self._lock:         threading.Lock    = threading.Lock()
        self._converting:   bool             = False
        self._pending:      bool             = False
        self._last_text:    str | None       = None
        self._last_base:    Path | None      = None
        self._last_output:  Path | None      = None
        self._last_sites:   frozenset[str]   = frozenset()
        # The text the build running now was started from.  A build asked
        # for while another runs waits its turn, so this is not always the
        # text that was last handed to convert().
        self.building_text: str | None       = None
        self._slide_info:   list             = []
        self._problems:     list             = []
        self._thumbnails:   list             = []
        # The stylesheet, kept from one render to the next.  The background
        # thread asks for it too.
        self._contexts = RenderContexts()
        # Live frames.  One worker at a time and at most one waiting
        # request: a keystroke arriving mid-render replaces the pending
        # request rather than queueing behind it, so the strip can never
        # fall a burst of stale frames behind the cursor.
        self._frame_lock:    threading.Lock = threading.Lock()
        self._frame_serial:  int            = 0
        self._frame_pending: tuple | None   = None
        self._frame_busy:    bool           = False
        # What the live path keeps from one keystroke to the next.
        self._live = LiveRenderer()
        # The HTML each build writes on its way to the PDF.  It lives in the
        # cache folder, never next to the document, because a file called
        # talk.html beside talk.md belongs to the writer.  One per
        # converter, reused by every build.
        self._html_file: Path | None = None

    # ── Public API ────────────────────────────────────────────────────────────

    def convert(self, text: str, base_dir: Path | None,
                output_path: Path) -> None:
        """
        Build the whole deck from *text* and write the PDF to *output_path*.

        Takes the document rather than a path to it, like the other two
        speeds do.  Whoever holds the text is the only one who knows what
        the deck currently says; asking for a file here would mean every
        build had to write one first, which is how Present and Export came
        to save the writer's document behind their back.

        *base_dir* is the document's folder, which is where its pictures
        live.  None means an unsaved draft, which has no folder yet.
        """
        self._start(text, base_dir, output_path, self.allowed_sites)

    def _start(self, text: str, base_dir: Path | None, output_path: Path,
               sites: frozenset[str]) -> None:
        with self._lock:
            self._last_text   = text
            self._last_base   = base_dir
            self._last_output = output_path
            self._last_sites  = sites
            if self._converting:
                self._pending = True
                return
            self._converting = True
            self.building_text = text

        self.emit("conversion-started")
        threading.Thread(
            target=self._build,
            args=(text, base_dir, output_path, sites),
            daemon=True,
        ).start()

    @property
    def slide_info(self) -> list:
        return list(self._slide_info)

    @property
    def thumbnails(self) -> list:
        return list(self._thumbnails)

    @property
    def problems(self) -> list:
        """
        What the last build has to say about a deck it rendered anyway.

        A missing picture, an overflowing slide and an uninstalled theme all
        produce a slide that looks intentional, so none of them can be left
        to the rendering to convey.
        """
        return list(self._problems)

    # ── Medium path: one slide, laid out and rasterized ───────────────────────

    def render_slide_async(
        self,
        text:      str,
        base_dir:  Path | None,
        index:     int,
        width_px:  int,
        callback,
    ) -> None:
        """
        Lay out and rasterize a single slide, off the main thread.

        This is the strip's live path, and it goes through the same WeasyPrint
        layout the PDF does — so what the writer sees is what the deck will
        be, down to where the slide runs out of room.

        *callback* is invoked on the main thread as ``callback(frame, error)``
        with exactly one of them set: a :class:`SlideFrame`, or the exception
        that stopped it.  A request that is superseded before it finishes is
        dropped silently and its callback never runs.
        """
        with self._frame_lock:
            self._frame_serial += 1
            self._frame_pending = (
                self._frame_serial, text, base_dir, index, width_px, callback,
                self.allowed_sites,
            )
            if self._frame_busy:
                return          # the running worker will pick this up
            self._frame_busy = True

        threading.Thread(target=self._frame_worker, daemon=True).start()

    def _frame_worker(self) -> None:
        """Render pending live frames until none is waiting, then retire."""
        while True:
            with self._frame_lock:
                request = self._frame_pending
                self._frame_pending = None
                if request is None:
                    self._frame_busy = False
                    return

            serial, text, base_dir, index, width_px, callback, sites = request
            frame: SlideFrame | None = None
            error: Exception | None  = None
            try:
                frame = self._render_frame(text, base_dir, index, width_px, sites)
            except Exception as exc:              # surfaced to the caller
                error = exc

            with self._frame_lock:
                superseded = serial != self._frame_serial

            # A newer keystroke has already been asked for; this frame would
            # only flash the wrong slide on its way to being replaced.
            if not superseded:
                GLib.idle_add(callback, frame, error)

    def _render_frame(
        self,
        text:     str,
        base_dir: Path | None,
        index:    int,
        width_px: int,
        sites:    frozenset[str] = frozenset(),
    ) -> SlideFrame:
        """Markdown → HTML → one-page PDF → PNG, plus the fold line."""
        deck = parse_deck(text)
        meta = deck.meta
        if not deck.slides:
            raise ValueError("No slides found — separate slides with ---")

        index = max(0, min(index, len(deck) - 1))
        ctx = self._render_context(meta, base_dir)
        sources = self._sources(meta, base_dir, sites)

        if _weasyprint is None:
            raise ImportError("WeasyPrint is not installed — cannot render.")

        # Every block is stamped with its document line, which is what turns
        # the laid-out box tree back into a line the writer can edit.  The
        # stylesheet is left out: the renderer hands it over already parsed.
        base_url = _base_url(base_dir)
        html, _info = deck_to_html(
            deck, "", ctx.logo_b64,
            width=ctx.width, height=ctx.height,
            base_url=base_url,
            only_index=index,
            sources=sources,
        )
        png, fold = self._live.render(
            html, ctx.css, base_url, sources,
            (ctx.width, ctx.height), width_px)

        return SlideFrame(
            png=png,
            fold_line=fold,
            index=index,
            n_slides=len(deck),
            width=ctx.width,
            height=ctx.height,
        )

    def invalidate_render_cache(self) -> None:
        """Drop the cached stylesheet — call after editing a theme on disk."""
        self._live.forget()
        self._contexts.forget()

    # ── Shared rendering setup ────────────────────────────────────────────────

    def _render_context(self, meta: dict,
                        base_dir: Path | None) -> RenderContext:
        """What a deck with the settings *meta* renders with."""
        return self._contexts.resolve(
            meta, base_dir, AppDefaults(self.theme, self.ratio,
                                        self.logo_path, self.logo_scale))

    # ── Background thread ─────────────────────────────────────────────────────

    def _lay_out(self, raw_text: str, base_dir: Path | None,
                 reveal: bool, sites: frozenset[str] = frozenset()):
        """
        Turn the document into a laid-out WeasyPrint document.

        Shared by the build and by the one-page-per-slide export, so both
        read pictures under the same rules and lay slides out the same way.
        Returns (render context, deck, html, slide_info, document).
        """
        deck = parse_deck(raw_text)
        ctx = self._render_context(deck.meta, base_dir)
        sources = self._sources(deck.meta, base_dir, sites)

        if not deck.slides:
            raise ValueError("No slides found — separate slides with ---")

        html, slide_info = deck_to_html(
            deck, ctx.css, ctx.logo_b64,
            width=ctx.width, height=ctx.height,
            base_url=_base_url(base_dir),
            reveal=reveal,
            sources=sources,
        )

        if _weasyprint is None:
            raise ImportError(
                "WeasyPrint is not installed — cannot generate PDF."
            )
        document = _weasyprint.HTML(
            string=html, base_url=_base_url(base_dir),
            url_fetcher=sources.fetcher(),
        ).render()
        sources.report(slide_info)
        return ctx, deck, html, slide_info, document

    def _build(self, raw_text: str, base_dir: Path | None, output_path: Path,
               sites: frozenset[str] = frozenset()) -> None:
        """Run one build on its thread, then give its memory back."""
        self._run(raw_text, base_dir, output_path, sites)
        # Not inside _run(): its locals hold the laid-out document until it
        # returns, and that is most of what there is to release.
        release_unused()

    def _run(self, raw_text: str, base_dir: Path | None, output_path: Path,
             sites: frozenset[str] = frozenset()) -> None:
        t0 = time.monotonic()
        try:
            # The PDF is the talk as it will be given, so a slide that
            # reveals in steps gets a page for each step.  The handout and
            # the exported images take each slide complete: both read
            # page_index, which is the slide's last step.
            ctx, deck, html, slide_info, wp_doc = self._lay_out(
                raw_text, base_dir, reveal=True, sites=sites)
            n_slides = len(deck)

            html_path = self._html_output()
            html_path.write_text(html, encoding="utf-8")

            # Read the laid-out pages back in the one order that gives right
            # answers (see pagination.page_the_deck).  The PDF it writes has
            # one page per slide, or per step of one.  The extra pages a
            # too-full slide spills onto are not slides, so they are left out.
            paged = page_the_deck(wp_doc, n_slides)
            pdf_bytes = paged.pdf
            pages     = paged.pages
            write_file(output_path, pdf_bytes, sync=False)

            for index, (info, fold, steps) in enumerate(
                    zip(slide_info, paged.folds, paged.steps)):
                info["fold_line"]  = fold
                # Which page of the file just written shows this slide
                # complete, and which pages its steps are on.
                info["page_index"] = steps[-1]
                info["step_pages"] = steps
                info["clipped"]    = index in paged.fragmented

            problems = build_problems(slide_info, ctx.warnings,
                                      deck.settings_problem)

            duration   = time.monotonic() - t0
            html_uri   = html_path.as_uri()
            thumbnails = render_thumbnails(pdf_bytes, n_slides, pages=pages)

            # Pass results as idle_add arguments — avoids writing to shared
            # state from the background thread (safe under free-threaded Python).
            GLib.idle_add(
                self._on_success,
                n_slides, duration, str(output_path), html_uri,
                slide_info, thumbnails, problems,
            )

        except Exception as exc:
            log.exception("Conversion failed")
            # Worded here, off the exception itself: by the time it is a
            # string, a PermissionError and a typo look the same.
            GLib.idle_add(self._on_failure, describe_failure(exc))

    # ── One page per slide ────────────────────────────────────────────────────

    def export_slides_pdf_async(self, text: str, base_dir: Path | None,
                                dest: Path, callback) -> None:
        """
        Write a PDF with each slide once, complete, to *dest*.

        The normal build gives a slide that reveals in steps one page per
        step, because that is how it is presented.  Someone reading the deck
        afterwards wants each slide once, so this lays the deck out again
        without steps.  It runs on its own thread and never touches the
        build's state.  *callback(error)* runs on the main thread, with None
        when the file was written.
        """
        sites = self.allowed_sites

        def _export() -> None:
            try:
                _ctx, deck, _html, _info, document = self._lay_out(
                    text, base_dir, reveal=False, sites=sites)
                write_file(dest, page_the_deck(document, len(deck)).pdf)
                GLib.idle_add(callback, None)
            except Exception as exc:              # reported to the writer
                log.exception("One-page-per-slide export failed")
                GLib.idle_add(callback, exc)

        def _work() -> None:
            _export()
            # After _export() returns, as with a build: its locals hold the
            # laid-out document, a whole deck's worth.
            release_unused()

        threading.Thread(target=_work, daemon=True).start()

    # ── Where things may be read from, and written to ─────────────────────────

    def self_contained_html(self, html_path: Path, text: str,
                            base_dir: Path | None) -> tuple[str, list[str]]:
        """
        The built page at *html_path* with its pictures and fonts inside it,
        read under the same policy the build of *text* used, and the
        addresses that had to stay addresses (see slides/self_contained.py).
        """
        meta, _body = parse_frontmatter(text)
        page = Path(html_path).read_text(encoding="utf-8")
        return self_contained(
            page, self._sources(meta, base_dir, self.allowed_sites),
            _base_url(base_dir))

    def sites_asked_for(self, text: str, base_dir: Path | None) -> list[str]:
        """
        The web sites a deck wants to load from: its pictures and what its
        stylesheet names.  None for one that does not ask to.
        """
        # Before reading it: hardly any deck asks, and every build comes by.
        if "remote_images" not in text:
            return []
        deck = parse_deck(text)
        if not wants_remote_images(deck.meta):
            return []
        try:
            css = self._render_context(deck.meta, base_dir).css
        except Exception:               # the build is what reports that
            css = ""
        return named_sites((image.src for slide in deck.slides
                            for image in slide.images), css)

    def _sources(self, meta: dict, base_dir: Path | None,
                 sites: frozenset[str] = frozenset()) -> SourcePolicy:
        """
        What this document may load: its folder, the themes, those *sites*.

        An unsaved draft may also use the guide's pictures (slides/guide.py),
        and any file its writer pointed it at.
        """
        return SourcePolicy(base_dir or guide.FOLDER, extra_roots=theme_roots(),
                            deck_asks=wants_remote_images(meta), sites=sites,
                            local_anywhere=base_dir is None)

    def _html_output(self) -> Path:
        """The cache file each build writes its HTML to (see __init__)."""
        with self._lock:
            if self._html_file is None:
                cache = Path(GLib.get_user_cache_dir()) / "presence"
                cache.mkdir(parents=True, exist_ok=True)
                fd, name = tempfile.mkstemp(prefix="build-", suffix=".html",
                                            dir=cache)
                os.close(fd)
                self._html_file = Path(name)
            return self._html_file

    def discard_html_output(self) -> None:
        """Delete the build's HTML file.  The window calls this on closing."""
        with self._lock:
            path, self._html_file = self._html_file, None
        if path is not None:
            path.unlink(missing_ok=True)

    # ── Main-thread callbacks ─────────────────────────────────────────────────

    def _on_success(self, n_slides: int, duration: float,
                    pdf_path: str, html_uri: str,
                    slide_info: list, thumbnails: list,
                    problems: list) -> bool:
        # Store results on the main thread — no cross-thread data race.
        self._slide_info = slide_info
        self._thumbnails = thumbnails
        self._problems   = problems
        with self._lock:
            self._converting = False
            pending          = self._pending
            self._pending    = False
            pending_text     = self._last_text
            pending_base     = self._last_base
            pending_out      = self._last_output
            pending_sites    = self._last_sites

        self.emit("conversion-complete", n_slides, duration, pdf_path, html_uri)

        # pending_base may be None: that is an unsaved draft, not a mistake.
        if pending and pending_text is not None and pending_out:
            self._start(pending_text, pending_base, pending_out, pending_sites)
        return GLib.SOURCE_REMOVE

    def _on_failure(self, message: str) -> bool:
        self._problems = []
        with self._lock:
            self._converting = False
            pending          = self._pending
            self._pending    = False
            pending_text     = self._last_text
            pending_base     = self._last_base
            pending_out      = self._last_output
            pending_sites    = self._last_sites

        self.emit("conversion-failed", message)

        # Run the queued conversion even after failure so watch mode recovers
        # automatically on the next save.
        # pending_base may be None: that is an unsaved draft, not a mistake.
        if pending and pending_text is not None and pending_out:
            self._start(pending_text, pending_base, pending_out, pending_sites)
        return GLib.SOURCE_REMOVE



def _base_url(base_dir: Path | None) -> str:
    """
    The folder WeasyPrint reads relative addresses against.

    An unsaved draft has no folder of its own, so it borrows the guide's
    (slides/guide.py).  The pictures its writer adds have full paths, which
    work from anywhere.
    """
    return str(base_dir or guide.FOLDER)
