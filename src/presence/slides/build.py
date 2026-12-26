"""
build.py — A deck, laid out and written as a PDF.

The one place that does this, for the window, its one-page-per-slide export
and the command line, so that they make the same PDF and find the same things
wrong with it.  Who may load what, where the result goes and who is told are
the caller's.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from .html import deck_to_html
from .pagination import page_the_deck
from .render_context import RenderContext
from .sources import SourcePolicy, noting_fetcher

if TYPE_CHECKING:                # a build reads a deck; it never makes one
    from ..model import Deck


@dataclass(frozen=True)
class Built:
    """What a build made of a deck."""

    pdf:        bytes
    html:       str
    #: One dict per slide: what it says, its pages, and what is wrong with it.
    slide_info: list[dict]
    #: The page showing each slide complete — its last step.
    pages:      list[int]
    #: Every file the build read or looked for, and its state just before.
    files:      dict[Path, tuple] = field(default_factory=dict)


def build_deck(deck: Deck, look: RenderContext, sources: SourcePolicy,
               base_url: str, reveal: bool = True) -> Built:
    """
    Lay *deck* out as *look* says, loading what *sources* allows.

    With *reveal* the PDF is the talk as it will be given, so a slide that
    reveals in steps gets a page for each.  Whatever is *about* the talk, as
    the handout and the exported images are, takes each slide complete: both
    read ``page_index``, which is the slide's last step.

    The laid-out document is let go before this returns; it is by far the
    most of what a build holds.
    """
    if not deck.slides:
        raise ValueError(
            "No slides found. Separate slides with `---` in your Markdown.")
    html, slide_info = deck_to_html(
        deck, look.css, look.logo_b64,
        width=look.width, height=look.height,
        base_url=base_url, reveal=reveal, sources=sources)

    files: dict[Path, tuple] = {}
    pictures: dict = {}
    document = _lay_out(html, base_url, sources, files, pictures)
    sources.report(slide_info, [url for url, picture in pictures.items()
                                if picture is None])
    for path, state in sources.looked_at().items():
        files.setdefault(path, state)

    # Everything the document has to be asked, in the one order that gives
    # right answers (see pagination.page_the_deck).  The extra pages a too-full
    # slide spills onto are not slides, so they are left out of the PDF.
    paged = page_the_deck(document, len(deck))
    for index, (info, fold, steps) in enumerate(
            zip(slide_info, paged.folds, paged.steps)):
        info["fold_line"]  = fold
        info["page_index"] = steps[-1]
        info["step_pages"] = steps
        info["clipped"]    = index in paged.fragmented
    return Built(paged.pdf, html, slide_info, paged.pages, files)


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
