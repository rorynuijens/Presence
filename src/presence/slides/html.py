"""
html.py — Assemble the full HTML document from rendered slide fragments.

What each arrangement of a slide looks like is ``slides/kinds/``.
"""

import html as _html
import re
from dataclasses import replace
from typing import TYPE_CHECKING

from . import agenda, chart, links, reveal as reveal_steps
from . import stamps
from .chart_colours import colours_in
from .chart_parts import Words
from .kinds import SlideContent, render_slide
from .layout import LayoutPlan, choose_layout
from .sources import (INLINE, INSIDE, LOCAL, NOT_ALLOWED, OUTSIDE, REMOTE,
                      REMOTE_OFF, SourcePolicy, wants_remote_images)
from .utils import image_aspect

if TYPE_CHECKING:                # the renderer reads a deck; it never makes one
    from ..model import Deck, Slide


def deck_to_html(
    deck:     "Deck",
    css:      str,
    logo_b64: str | None,
    *,
    width:    int = 1280,
    height:   int = 720,
    base_url: str | None = None,
    only_index: int | None = None,
    reveal: bool = False,
    sources: SourcePolicy | None = None,
    with_skipped: bool = True,
    look: str | None = None,
    words: Words | None = None,
) -> tuple[str, list[dict]]:
    """
    Turn a deck into one HTML page.

    Returns the page and a list with one dict per slide: its title, its
    notes, and anything the build has to warn about (missing pictures, or
    pictures the deck is not allowed to load).

    Every block is stamped with the document line it came from, when the
    deck's slides know their lines, so the fold can point at the line that
    does not fit.  The options:

    * *only_index* — lay out just this one slide.  The live render uses it
      to redraw the slide being typed.  The rest of the deck is still read,
      so slide numbers and picture sides come out the same as in the build.
    * *reveal* — write a slide that reveals in steps once per step, with
      the parts not shown yet hidden.  Only the PDF build asks for this.
      It needs line numbers, because steps are found by line.
    * *sources* — which pictures the deck may load (see sources.py).  If
      it is not given, the deck may read its own folder, and nothing on
      the web.
    * *with_skipped* — write the skipped slides too, after all the others, so
      that a theme that counts slides counts the talk's.  An export does not.
    * *look* — the stylesheet, for a page that is written without its *css*.
      A chart needs its colours all the same.
    * *words* — how tall the theme's words are, for the charts among them
      (see chart_measure.py).
    """
    meta = deck.meta
    if sources is None:
        sources = SourcePolicy(base_url,
                               deck_asks=wants_remote_images(meta))
    footer = str(meta.get("footer") or "").strip()
    fragments: dict[int, list[str]] = {}
    cover = deck.first_is_title and 0 not in deck.skipped
    slide_info: list[dict] = []

    for i, slide in enumerate(deck.slides):
        # The renderer's own copy of each picture: screening blanks the
        # address of one the deck may not load.
        images = [img.as_dict() for img in slide.images]
        info = _facts(deck, slide, images, sources)
        slide_info.append(info)
        # Markdown rendering is the only costly step here; skip it entirely
        # for slides the caller will not display.
        if only_index is not None and i != only_index:
            continue

        content = SlideContent(
            markdown=info["body"],
            images=images,
            plan=_plan(deck, slide, info["body"], images, base_url),
            page_num=deck.talk_positions[i] + (0 if cover else 1),
            total=len(deck.talk) - (1 if cover else 0),
            logo_b64=logo_b64,
            meta=meta,
            theme=slide.directives.get("theme", ""),
            width=width, height=height,
            base_url=base_url,
            line_offset=slide.start_line,
            colours=colours_in(css if look is None else look,
                               slide.directives.get("theme", "")),
            measures=words or Words(),
        )
        fragment = render_slide(content)
        if slide.has_agenda:
            fragment = agenda.fill(fragment, deck.sections)
        fragment = _stamped(fragment, slide, content.plan, footer, info)
        fragments[i] = _in_steps(fragment, slide, info) if reveal else [fragment]

    written = deck.running_order if with_skipped else deck.talk
    return (_document(meta, css, [fragment for slide in written
                                  for fragment in fragments.get(slide.index, ())]),
            slide_info)


# ── One slide ─────────────────────────────────────────────────────────────────

def _facts(deck: "Deck", slide: "Slide", images: list[dict],
           sources: SourcePolicy) -> dict:
    """
    What the build has to know about a slide, or say about it.

    Gathered for every slide, also those a single-slide render leaves out, so
    that render still reports the whole deck's broken picture paths rather
    than only the one under the cursor.  Blanks the pictures in *images* the
    deck may not load.
    """
    screened = _screen_images(images, sources)
    # The step markers and directives are already out of this text.  An
    # agenda's marker becomes a placeholder on the same line, filled with the
    # deck's sections once the slide is rendered (agenda.py).
    body = agenda.mark(slide.cleaned) if slide.has_agenda else slide.cleaned
    skipped = slide.index in deck.skipped
    info: dict = {
        "title": slide.title if skipped else slide.title_at(
            deck.talk_positions[slide.index]),
        "notes": slide.notes,
        "body":  body,
        # Pictures that are not there or that the deck may not load, which
        # the build has to say out loud: see sources.py and diagnostics.py.
        **screened,
    }
    charts = chart.problems(body, str(deck.meta.get("lang") or ""))
    if charts:
        info["chart_problems"] = list(charts)
    lost = links.left_out(body)
    if lost:
        info["lost_links"] = list(lost)
    if slide.has_agenda and not deck.sections:
        info["empty_agenda"] = True
        info["skipped_sections"] = any(s.starts_section for s in deck.slides)
    if skipped:
        info["skipped"] = True
    if slide.asks_skip_section and not slide.starts_section:
        info["no_section_to_skip"] = True
    return info


def _plan(deck: "Deck", slide: "Slide", markdown: str, images: list[dict],
          base_url: str | None) -> LayoutPlan:
    """
    How the slide is arranged; see layout.py for the rules.

    Asked for every slide, not only the ones with pictures, because the plan
    is also what gets published on the slide div — a slide of pure text still
    says so.  Shapes are read from the file headers (cached on mtime), and
    which side a lone picture takes depends on how many came before it in the
    whole deck, so a single-slide render arrives at the build's answer.
    """
    aspects = [image_aspect(img.get("src", ""), base_url) for img in images]
    plan = choose_layout(markdown, images, aspects,
                         deck.side_ordinals[slide.index])
    # The cover is the arrangement it is, rather than the one its content
    # would otherwise have earned.
    return replace(plan, kind="title") if slide.is_title else plan


def _stamped(fragment: str, slide: "Slide", plan: LayoutPlan, footer: str,
             info: dict) -> str:
    """The slide with everything written on it that is not its arrangement."""
    # Its own index is what lets the build say which page each slide starts
    # on: a slide whose content overflows its box makes WeasyPrint emit a
    # continuation page, so a PDF page number is not a slide number.
    fragment = stamps.stamp_index(stamps.stamp_layout(fragment, plan),
                                  slide.index)
    variant, refused = stamps.variant_attrs(slide.directives)
    if variant:
        fragment = stamps.stamp_attrs(fragment, variant)
    if refused:
        info["bad_background"] = refused
    if slide.is_title:           # a cover carries no footer and no number
        return fragment
    return stamps.furnish(
        fragment, footer,
        number=(slide.directives.get("number", "").lower() != "off"
                and not info.get("skipped")))


def _in_steps(fragment: str, slide: "Slide", info: dict) -> list[str]:
    """
    One copy of the slide per step, each hiding what has not been reached.

    The boundaries are moved into the document's own line numbering, which is
    what the blocks were stamped with.
    """
    if not slide.steps or slide.start_line is None:
        return [fragment]
    steps = [slide.start_line + line for line in slide.steps]
    info["steps"] = len(steps) + 1
    return [stamps.stamp_step(copy, step, len(steps) + 1)
            for step, copy in enumerate(reveal_steps.expand(fragment, steps))]


# Where each thing sources.py can say about a picture is noted.
_HELD_BACK = {
    OUTSIDE:     "outside_images",
    REMOTE_OFF:  "remote_images",
    NOT_ALLOWED: "not_allowed_images",
    INSIDE:      "network_images",
}


def _screen_images(images: list[dict],
                   sources: SourcePolicy) -> dict[str, list[str]]:
    """
    Check every picture against *sources*, and take out the ones not allowed.

    A picture the deck may not load, or that is too large to, gets an empty
    address, so nothing downstream can read it: not WeasyPrint, not Pillow,
    not the size check.  Returns the addresses the build may have to warn
    about, by what is the matter.  ``local_images`` and ``fetched_images`` are
    the ones that will be loaded; ``SourcePolicy.report()`` goes through them
    afterwards.
    """
    said: dict[str, list[str]] = {
        "missing_images": [], "large_images": [], "unloaded_images": [],
        "slow_images": [], "excess_images": [], "damaged_images": [], "local_images": [],
        "fetched_images": [], **{key: [] for key in _HELD_BACK.values()}}
    for img in images:
        # From here on it is the file's own name, for all that read it.
        src = img["src"] = sources.as_named(img.get("src", ""))
        verdict, path = sources.check(src)
        if verdict == LOCAL:
            if path is None or not path.is_absolute():
                continue
            if not sources.is_file(path):
                said["missing_images"].append(src)
            elif sources.too_large(path):
                said["large_images"].append(src)
                img["src"] = ""
            else:
                said["local_images"].append(src)
        elif verdict in (INLINE, REMOTE):
            said["fetched_images"].append(src)
        else:
            img["src"] = ""
            if src:                     # an empty one is still being typed
                said[_HELD_BACK.get(verdict, "unloaded_images")].append(src)
    return said


# ── The page around them ──────────────────────────────────────────────────────

_STYLE_END = re.compile(r"</(?=style)", re.IGNORECASE)


def _held_in(css: str) -> str:
    """
    *css*, unable to end the ``<style>`` element it is put in.

    A theme or a deck's own stylesheet can come from anyone, and what follows
    a ``</style>`` in it would be read as part of the page.  To CSS the
    backslash changes nothing, so a picture written into the stylesheet with
    a ``</style>`` of its own still shows.
    """
    return _STYLE_END.sub(r"<\\/", css)


def _document(meta: dict, css: str, fragments: list[str]) -> str:
    """The whole page, as WeasyPrint and Export HTML read it."""
    lang = _html.escape(str(meta.get("lang", "en")) or "en")
    return f"""<!DOCTYPE html>
<html lang="{lang}">
<head>
<meta charset="UTF-8">
{_document_metadata(meta)}
<meta http-equiv="Content-Security-Policy"
      content="default-src 'self' data:; style-src 'unsafe-inline'; script-src 'none';">
<style>{_held_in(css)}</style>
</head>
<body>
{''.join(fragments)}
</body>
</html>"""


def _document_metadata(meta: dict) -> str:
    """
    The deck's title and author, as the document's own metadata.

    WeasyPrint copies these into the PDF, where a screen reader, a file
    manager and a PDF viewer's title bar all look for them.
    """
    parts = []
    title = str(meta.get("title") or "").strip()
    if title:
        parts.append(f"<title>{_html.escape(title)}</title>")
    author = str(meta.get("author") or "").strip()
    if author:
        parts.append(f'<meta name="author" content="{_html.escape(author)}">')
    return "\n".join(parts)
