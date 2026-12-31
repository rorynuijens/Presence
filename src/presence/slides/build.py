"""
build.py — A deck, laid out and written as a PDF.

The one place that does this, for the window, its one-page-per-slide export
and the command line, so that they make the same PDF and find the same things
wrong with it.  Who may load what, where the result goes and who is told are
the caller's.

The page is written here; WeasyPrint and Poppler work on it in a process of
their own (``worker.py``, decision 0033), because a small deck can keep them
busy for ever.  When they get no further, each slide is laid out by itself to
find out which one it is.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Collection, Container, Mapping
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import limits
from .chart_measure import words_of
from .html import deck_to_html
from .lighter import lighten
from .message import Message
from .pagination import Paged, page_the_deck, talk_pdf
from .render_context import RenderContext
from .sources import SourcePolicy, noting_fetcher
from .thumbnails_render import is_placeholder, render_thumbnails
from .worker import Told, TookTooLong, Worker, report

if TYPE_CHECKING:                # a build reads a deck; it never makes one
    from ..model import Deck


class TooSlowToDraw(ValueError):
    """The deck, or the slide it names, cannot be drawn in a sensible time."""

    def __init__(self, slide: int | None) -> None:
        self.slide = slide
        super().__init__(
            Message("The presentation takes too long to draw, so the build was "
                    "stopped. Try splitting it into more than one file.")
            if slide is None else
            Message("Slide {number} takes too long to draw, so the build was "
                    "stopped. Look for a very detailed SVG picture, or a very "
                    "long piece of text without spaces.", number=slide + 1))


@dataclass(frozen=True)
class Built:
    """What a build made of a deck."""

    pdf:        bytes
    html:       str
    #: One dict per slide: what it says, its pages, and what is wrong with it.
    slide_info: list[dict]
    #: The same with the skipped slides after the others, for the talk itself.
    stage_pdf:  bytes
    #: The page showing each slide complete — its last step.
    pages:      list[int]
    #: Every file the build read or looked for, and its state just before.
    files:      dict[Path, tuple] = field(default_factory=dict)
    #: A PNG of each slide, if they were asked for.
    thumbnails: list[bytes | None] = field(default_factory=list)
    #: The same by the print of its page (page_prints.py), for the next build.
    drawn:      dict[str, bytes] = field(default_factory=dict)


@dataclass(frozen=True)
class _LaidOut:
    """What comes back from laying out a page."""

    paged:      Paged
    files:      dict[Path, tuple]
    #: The addresses of pictures that could not be used, and what was noted.
    failed:     list[str]
    noted:      dict[str, str]
    thumbnails: list[bytes | None]
    #: The PDF without the skipped slides, if there are any.
    talk:       bytes | None = None


def build_deck(deck: Deck, look: RenderContext, sources: SourcePolicy,
               base_url: str, reveal: bool = True, *, worker: Worker,
               thumbnails: bool = False, told: Told | None = None,
               drawn: Mapping[str, bytes] | None = None,
               keep_in: Path | None = None) -> Built:
    """
    Lay *deck* out as *look* says, loading what *sources* allows.

    With *reveal* the PDF is the talk as it will be given, so a slide that
    reveals in steps gets a page for each.  Whatever is *about* the talk, as
    the handout and the exported images are, takes each slide complete: both
    read ``page_index``, which is the slide's last step.

    *worker* does the drawing, and stopping it stops the build.  *told* hears
    how far it is: ``"slide"`` and an index, or ``"web"`` and a site.

    *drawn* are the thumbnails of the build before, so that only slides that
    look different are drawn again, and *keep_in* is a folder for the smaller
    copies of its photos (lighter.py).

    A skipped slide is laid out too, because the strip and the presenter show
    it, but it is in neither ``Built.pdf`` nor ``Built.html``.

    Raises :class:`TooSlowToDraw` for a deck that would take for ever.
    """
    if not deck.slides:
        raise ValueError(Message(
            "No slides found. Separate slides with `---` in your Markdown."))
    if not deck.talk:
        raise ValueError(Message(
            "Every slide is skipped, so there is nothing to show."))
    write = partial(deck_to_html, deck, look.css, look.logo_b64,
                    words=words_of(deck, look.css, (look.width, look.height),
                                   base_url, sources, worker),
                    width=look.width, height=look.height, base_url=base_url)
    html, slide_info = write(reveal=reveal, sources=sources)

    # The slide each page is of, as long as none of them spills over.
    owners = [slide.index for slide in deck.running_order
              for _step in range(slide_info[slide.index].get("steps", 1))]
    reached, drawing = 0, False

    def heard(kind: str, which: Any) -> None:
        nonlocal reached, drawing
        if kind == "page":
            reached = owners[min(which, len(owners) - 1)]
        elif kind == "drawn":
            reached, drawing = which, True
        if told is not None:
            told(*(("web", which) if kind == "web" else ("slide", reached)))

    try:
        laid_out: _LaidOut = worker.call(
            lay_out_deck, html, base_url, sources, len(deck), thumbnails,
            frozenset(drawn or ()), keep_in, deck.skipped,
            stall=limits.STALL_SECONDS, in_all=limits.BUILD_SECONDS, told=heard)
    except TookTooLong:
        raise TooSlowToDraw(
            reached if drawing else
            _slow_slide(write, len(deck), reached, base_url, sources, worker)
        ) from None

    paged = laid_out.paged
    sources.report(slide_info, laid_out.failed, laid_out.noted)
    files = laid_out.files
    for path, state in sources.looked_at().items():
        files.setdefault(path, state)

    for index, (info, fold, steps) in enumerate(
            zip(slide_info, paged.folds, paged.steps)):
        info["fold_line"]  = fold
        info["page_index"] = steps[-1]
        info["step_pages"] = steps
        info["clipped"]    = index in paged.fragmented
    prints = paged.slide_prints
    pictures = [picture or (drawn or {}).get(of)
                for of, picture in zip(prints, laid_out.thumbnails)]
    if deck.skipped:
        html, _info = write(reveal=reveal, sources=sources, with_skipped=False)
    return Built(laid_out.talk or paged.pdf, html, slide_info, paged.pdf,
                 paged.pages, files, pictures,
                 {of: picture for of, picture in zip(prints, pictures)
                  if of and picture})


def _slow_slide(write: Callable, n_slides: int, reached: int, base_url: str,
                sources: SourcePolicy, worker: Worker) -> int | None:
    """
    The slide that takes too long by itself, or None if no single one does.

    A slide that spills over makes the count of pages run ahead of the
    slides, so it is the one the count had *reached* or one before it.
    """
    offline = sources.offline()
    for index in [*range(reached, -1, -1), *range(reached + 1, n_slides)]:
        html, _info = write(only_index=index, sources=offline)
        try:
            worker.call(lay_out_deck, html, base_url, offline, 1, False,
                        stall=limits.ONE_SLIDE_SECONDS,
                        in_all=limits.ONE_SLIDE_SECONDS)
        except TookTooLong:
            return index
    return None


# ── In the worker ─────────────────────────────────────────────────────────────

class _PageCounter(logging.Handler):
    """Reports each page WeasyPrint says it starts on."""

    def emit(self, record: logging.LogRecord) -> None:
        if "Creating layout" in str(record.msg) and record.args:
            page = record.args[0]       # type: ignore[index]
            if isinstance(page, int):
                report("page", page - 1)


def count_pages() -> None:
    """Have WeasyPrint's pages reported, in this process, from now on."""
    progress = logging.getLogger("weasyprint.progress")
    if not any(isinstance(h, _PageCounter) for h in progress.handlers):
        progress.addHandler(_PageCounter())
        progress.setLevel(logging.INFO)
        progress.propagate = False


def lay_out_deck(html: str, base_url: str, sources: SourcePolicy,
                 n_slides: int, thumbnails: bool,
                 drawn: Container[str] = (),
                 keep_in: Path | None = None,
                 skipped: Collection[int] = ()) -> _LaidOut:
    """
    The page *html* of *n_slides* as a PDF, and what there is to know of it.

    A slide whose page has a print in *drawn* gets no thumbnail.

    Called in a worker, so everything it is given and returns can be sent.
    """
    count_pages()
    files: dict[Path, tuple] = {}
    pictures: dict = {}
    document = _lay_out(html, base_url, sources, files, pictures)
    lighten(document, keep_in)
    # Everything the document has to be asked, in the one order that gives
    # right answers (see pagination.page_the_deck).  The extra pages a too-full
    # slide spills onto are not slides, so they are left out of the PDF.
    paged = page_the_deck(document, n_slides)
    talk = talk_pdf(document, n_slides, skipped) if skipped else None
    del document                        # by far the most of what this holds
    unchanged = {slide for slide, of in enumerate(paged.slide_prints)
                 if of in drawn}
    pictures_of = (render_thumbnails(paged.pdf, n_slides, pages=paged.pages,
                                     skip=unchanged) if thumbnails else [])
    for slide, png in enumerate(pictures_of):
        if paged.slide_prints[slide] and png and is_placeholder(png):
            paged.prints[paged.pages[slide]] = ""       # try again next time
    return _LaidOut(
        paged, files,
        [url for url, picture in pictures.items() if picture is None],
        sources.noted, pictures_of, talk)


def _lay_out(html: str, base_url: str, sources: SourcePolicy,
             files: dict[Path, tuple], pictures: dict):
    """
    WeasyPrint's document for *html*.

    *files* gets the state of each file it loads, and *pictures* what became
    of each picture, by address: None for one it could not use.
    """
    try:
        import weasyprint
    except ImportError as exc:
        raise ImportError(
            "Missing weasyprint: sudo dnf install python3-weasyprint  "
            "(or pip install weasyprint)") from exc
    return weasyprint.HTML(
        string=html, base_url=base_url,
        url_fetcher=noting_fetcher(sources, files)(),
    ).render(cache=pictures)
