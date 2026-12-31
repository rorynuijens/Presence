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

Both are laid out in processes of their own (``slides/worker.py``), so that a
build can be stopped and a slide that takes for ever holds up nothing.
"""
from __future__ import annotations

import dataclasses
import logging
import threading
import time
from pathlib import Path
from typing import Any

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import GLib, GObject

from .build_file import BuildFolder, write_build
from .i18n import said
from .memory import release_unused
from .model import Deck, parse_deck
from .slides import guide
from .slides.build import build_deck
from .slides.chart_measure import words_of
from .slides.html import deck_to_html
from .slides.live import LiveProcess
from .slides.theme_loader import file_state, theme_roots
from .slides.sources import SourcePolicy, wants_remote_images
from .slides.web import named_sites
from .slides.self_contained import self_contained
from .slides.frontmatter import parse_frontmatter
from .slides.render_context import (AppDefaults, RenderContext,
                                    RenderContexts)
from .slides.diagnostics import Problem, build_problems, describe_failure
from .slides.worker import Stopped, Worker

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


@dataclasses.dataclass(frozen=True)
class _Request:
    """One build, as it was asked for."""
    text:     str
    base_dir: Path | None
    output:   Path | None
    app:      AppDefaults
    sites:    frozenset[str]
    asked_for: object
    replace:  bool


class Converter(GObject.Object):
    __gsignals__ = {
        "conversion-started": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "conversion-complete": (
            GObject.SignalFlags.RUN_FIRST, None,
            (int, float, str, str),
        ),
        "conversion-failed": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "conversion-stopped": (GObject.SignalFlags.RUN_FIRST, None, ()),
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
        # The newest build asked for while another one runs.
        self._pending:      _Request | None  = None
        # The process the running build is laid out in, and what it is busy
        # with: ("slide", index) or ("web", site), or None if it has not said.
        self._worker:       Worker | None    = None
        self.busy_with:     tuple[str, Any] | None = None
        # The text the build running now was started from.  A build asked
        # for while another runs waits its turn, so this is not always the
        # text that was last handed to convert().
        self.building_text: str | None       = None
        # And what convert() was told it is for.
        self.building_for:  object           = None
        self._slide_info:   list             = []
        self._problems:     list             = []
        # What the last build was made from, apart from the text: its settings
        # and folder, then the state of all that decided its look, the sites
        # it could load from, and the state of each file.
        self._made_from:    tuple | None     = None
        self._thumbnails:   list             = []
        #: The PDF with the skipped slides too, for the presenter.  None when
        #: the last build skipped nothing, and its own PDF has them all.
        self.stage_pdf:     Path | None      = None
        # The same by what each slide's page looks like, for the next build.
        self._drawn:        dict[str, bytes] = {}
        # The deck the last build was made of.
        self._deck:         Deck | None      = None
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
        self._live = LiveProcess()
        # Where the builds write what does not go beside the deck: the HTML on
        # its way to the PDF, because a file called talk.html beside talk.md
        # belongs to the writer, and the PDF when it cannot go there.  One
        # folder per converter, reused by every build.
        self._folder = BuildFolder()

    # ── Public API ────────────────────────────────────────────────────────────

    def convert(self, text: str, base_dir: Path | None,
                output_path: Path | None, asked_for: object = None,
                replace: bool = False) -> None:
        """
        Build the whole deck from *text* and write the PDF to *output_path*.

        If that is None, or a file no build made, the PDF goes to the cache
        instead (build_file.py; *replace* is explained there).  Where it went
        is in ``conversion-complete``.

        Takes the document rather than a path to it, like the other two
        speeds do.  Whoever holds the text is the only one who knows what
        the deck currently says; asking for a file here would mean every
        build had to write one first, which is how Present and Export came
        to save the writer's document behind their back.

        *base_dir* is the document's folder, which is where its pictures
        live.  None means an unsaved draft, which has no folder yet.

        *asked_for* comes back as ``building_for``, so that whoever asked can
        tell this build from the others.
        """
        request = _Request(text, base_dir, output_path, self._app_defaults(),
                           self.allowed_sites, asked_for, replace)
        with self._lock:
            if self._converting:
                self._pending = request
                return
        self._start(request)

    def _start(self, request: _Request) -> None:
        with self._lock:
            self._converting = True
            self._worker = Worker()
        self.busy_with = None
        self.building_text = request.text
        self.building_for  = request.asked_for
        self.emit("conversion-started")
        threading.Thread(
            target=self._build, args=(request,), daemon=True).start()

    def stop(self) -> None:
        """
        End the running build, and forget the one waiting behind it.

        ``conversion-stopped`` follows, unless it had finished already.
        """
        with self._lock:
            self._pending = None
            worker = self._worker
        if worker is not None:
            worker.stop()

    def shut_down(self) -> None:
        """End everything this started.  For a closing window."""
        self.stop()
        self._live.close()
        self._folder.close()

    @property
    def slide_info(self) -> list:
        return list(self._slide_info)

    @property
    def deck(self) -> Deck | None:
        """The deck the last build was made of."""
        return self._deck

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
            raise ValueError("No slides found.")

        index = max(0, min(index, len(deck) - 1))
        ctx = self._render_context(meta, base_dir)
        sources = self._sources(meta, base_dir, sites)

        # Every block is stamped with its document line, which is what turns
        # the laid-out box tree back into a line the writer can edit.  The
        # stylesheet is left out: the renderer hands it over already parsed.
        base_url, size = _base_url(base_dir), (ctx.width, ctx.height)
        html, _info = deck_to_html(
            deck, "", ctx.logo_b64,
            width=ctx.width, height=ctx.height,
            base_url=base_url,
            only_index=index, sources=sources, look=ctx.css, words=words_of(
                deck, ctx.css, size, base_url, sources, self._live.worker))
        png, fold = self._live.render(
            html, ctx.css, base_url, sources, size, width_px)

        return SlideFrame(
            png=png, fold_line=fold,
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

    def _app_defaults(self) -> AppDefaults:
        """What a deck that does not name one gets, as it is set now."""
        return AppDefaults(self.theme, self.ratio, self.logo_path,
                           self.logo_scale)

    @property
    def settings(self) -> tuple:
        """All of this converter's own that a build depends on."""
        return self._app_defaults(), self.allowed_sites

    def _render_context(self, meta: dict,
                        base_dir: Path | None) -> RenderContext:
        """What a deck with the settings *meta* renders with."""
        return self._contexts.resolve(meta, base_dir, self._app_defaults())

    def built_from_what_is_there(self, base_dir: Path | None) -> bool:
        """
        Whether the last build would come out the same, as far as anything
        but the text goes, for a deck in *base_dir*.

        A picture, theme, logo or stylesheet changed on disk makes another
        deck of the same words.  Only looks at when files changed, so it can
        be asked at every pause in typing.
        """
        if self._made_from is None:
            return False
        meta, folder, look, sites, files = self._made_from
        try:
            return (folder == base_dir and sites == self.allowed_sites
                    and look == self._contexts.state(meta, folder,
                                                     self._app_defaults())
                    and all(file_state(path) == state
                            for path, state in files.items()))
        except (OSError, ValueError):
            return False                # no themes at all: let a build say so

    # ── Background thread ─────────────────────────────────────────────────────

    def _built(self, deck: Deck, base_dir: Path | None, app: AppDefaults,
               sites: frozenset[str], worker: Worker, **how):
        """What *deck* renders with, and the build of it."""
        look = self._contexts.resolve(deck.meta, base_dir, app)
        return look, build_deck(
            deck, look, self._sources(deck.meta, base_dir, sites),
            _base_url(base_dir), worker=worker,
            keep_in=self._cache_file(".pictures"), **how)

    def _build(self, request: _Request) -> None:
        """Run one build on its thread, then give its memory back."""
        self._run(request)
        # Not inside _run(): its locals hold the page and the PDF.
        release_unused()

    def _hear(self, kind: str, which) -> None:
        self.busy_with = kind, which

    def _run(self, request: _Request) -> None:
        worker = self._worker or Worker()
        try:
            self._run_in(worker, request)
        finally:
            worker.stop()               # it is one build's
            if self._folder.closed:
                self._folder.close()    # it may have written something since

    def _run_in(self, worker: Worker, request: _Request) -> None:
        t0 = time.monotonic()
        base_dir = request.base_dir
        try:
            # Looked at first, so that a change made during the build counts.
            deck = parse_deck(request.text)
            state = self._contexts.state(deck.meta, base_dir, request.app)
            look, built = self._built(
                deck, base_dir, request.app, request.sites, worker,
                thumbnails=True, told=self._hear, drawn=self._drawn)
            n_slides = len(deck)

            html_path = self._cache_file(".html")
            html_path.write_text(built.html, encoding="utf-8")
            written = write_build(built.pdf, request.output,
                                  lambda: self._cache_file(".pdf"),
                                  request.replace)
            stage = (write_build(built.stage_pdf, None,
                                 lambda: self._cache_file(".stage.pdf"))
                     if deck.skipped else None)

            slide_info = built.slide_info
            problems   = build_problems(slide_info, look.warnings,
                                        deck.settings_problem)
            made_from  = (deck.meta, base_dir, state, request.sites, built.files)
            duration   = time.monotonic() - t0
            html_uri   = html_path.as_uri()

            # Pass results as idle_add arguments — avoids writing to shared
            # state from the background thread (safe under free-threaded Python).
            GLib.idle_add(
                self._on_success,
                n_slides, duration, str(written), html_uri,
                slide_info, problems, made_from, deck, built.thumbnails,
                built.drawn, stage,
            )

        except Stopped:
            GLib.idle_add(self._on_stopped)
        except Exception as exc:
            if self._folder.closed:
                return                  # its folder went from under it
            log.exception("Conversion failed")
            # Worded here, off the exception itself: by the time it is a
            # string, a PermissionError and a typo look the same.
            GLib.idle_add(self._on_failure, said(describe_failure(exc)))

    # ── One page per slide ────────────────────────────────────────────────────

    def slides_pdf(self, text: str, base_dir: Path | None,
                   sites: frozenset[str]) -> tuple[bytes, list[Problem]]:
        """
        A PDF with each slide once, complete, and what is wrong with the deck.

        The normal build gives a slide that reveals in steps one page per
        step, because that is how it is presented.  Someone reading the deck
        afterwards wants each slide once, so this lays the deck out again
        without steps.  It takes as long as a build, so call it on a thread;
        it never touches the build's state.
        """
        deck = parse_deck(text)
        with Worker() as worker:
            look, built = self._built(
                deck, base_dir, self._app_defaults(), sites, worker,
                reveal=False)
        return built.pdf, build_problems(built.slide_info, look.warnings,
                                         deck.settings_problem)

    # ── Where things may be read from, and written to ─────────────────────────

    def self_contained_html(self, html_path: Path | None, text: str,
                            base_dir: Path | None) -> tuple[str, list[str]]:
        """
        The built page at *html_path* with its pictures and fonts inside it,
        read under the same policy the build of *text* used, and the
        addresses that had to stay addresses (see slides/self_contained.py).

        The built page has a copy of a slide for each of its reveal steps.
        Without *html_path* the page is written anew from *text*, with each
        slide once, complete.  Nothing is laid out, so that is quick.
        """
        meta, _body = parse_frontmatter(text)
        if html_path is not None:
            page = Path(html_path).read_text(encoding="utf-8")
        else:
            look = self._render_context(meta, base_dir)
            deck, base_url = parse_deck(text), _base_url(base_dir)
            sources = self._sources(meta, base_dir, self.allowed_sites)
            page, _info = deck_to_html(
                deck, look.css, look.logo_b64,
                width=look.width, height=look.height, base_url=base_url,
                with_skipped=False, sources=sources, words=words_of(
                    deck, look.css, (look.width, look.height), base_url, sources))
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

    def _cache_file(self, suffix: str) -> Path:
        """This converter's file in its cache folder (see __init__)."""
        return self._folder.file(suffix)

    # ── Main-thread callbacks ─────────────────────────────────────────────────

    def _on_success(self, n_slides: int, duration: float,
                    pdf_path: str, html_uri: str,
                    slide_info: list, problems: list, made_from: tuple,
                    deck: Deck, thumbnails: list, drawn: dict,
                    stage: Path | None) -> bool:
        # Store results on the main thread — no cross-thread data race.
        self._slide_info = slide_info
        self._thumbnails = thumbnails
        self._drawn      = drawn
        self.stage_pdf   = stage
        self._deck       = deck
        self._problems   = problems
        self._made_from  = made_from
        self.emit("conversion-complete", n_slides, duration, pdf_path, html_uri)
        self._start_pending()
        return GLib.SOURCE_REMOVE

    def _on_failure(self, message: str) -> bool:
        self._problems = []
        self.emit("conversion-failed", message)
        self._start_pending()
        return GLib.SOURCE_REMOVE

    def _on_stopped(self) -> bool:
        self.emit("conversion-stopped")
        self._start_pending()
        return GLib.SOURCE_REMOVE

    def _start_pending(self) -> None:
        """
        One build has ended, well or not: start the one that waited.

        Only now, after telling everyone: until then a new request waits too,
        so ``building_text`` and ``building_for`` are still those of the build
        that is being told about.
        """
        with self._lock:
            request, self._pending = self._pending, None
            self._converting = False
        if request is not None:
            self._start(request)


def _base_url(base_dir: Path | None) -> str:
    """
    The folder WeasyPrint reads relative addresses against.

    An unsaved draft has no folder of its own, so it borrows the guide's
    (slides/guide.py).  The pictures its writer adds have full paths, which
    work from anywhere.
    """
    return str(base_dir or guide.FOLDER)
