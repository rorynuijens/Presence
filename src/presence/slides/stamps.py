"""
stamps.py — What is written on a finished slide, whatever its arrangement.

Its number in the deck, what the layout measured, the writer's own class and
background, the footer, and which reveal step it is.  All of it goes onto the
rendered fragment in one place rather than in each arrangement, so a new
arrangement cannot be added without it.
"""

import html
import re

from . import colours

def stamp_attrs(html_frag: str, attrs: str) -> str:
    """Add *attrs* to the fragment's outermost slide div."""
    marker = '<div class="slide'
    at = html_frag.find(marker)
    if at == -1:
        return html_frag
    close = html_frag.find(">", at)
    if close == -1:
        return html_frag
    return html_frag[:close] + attrs + html_frag[close:]


def stamp_index(html_frag: str, index: int) -> str:
    """
    Add data-slide-index to the fragment's outermost slide div.

    Done here rather than in each of the five per-layout renderers, so a new
    layout cannot be added without it.
    """
    return stamp_attrs(html_frag, f' data-slide-index="{index}"')


def stamp_layout(html_frag: str, plan) -> str:
    """
    Publish what layout.py measured, on the slide div.

    These are the facts the arrangement was chosen from — how many pictures,
    what shape each one is, how much text shares the slide — rather than the
    arrangement itself. A stylesheet cannot count words or read an image
    header, so it cannot arrive at its own arrangement unless the engine says
    what it found. Stamped at the dispatch site for the same reason the slide
    index is: a sixth layout cannot be added without them.
    """
    attrs = (f' data-layout="{html.escape(plan.kind)}"'
             f' data-text="{html.escape(plan.text)}"'
             f' data-images="{plan.images}"')
    if plan.shapes:
        attrs += f' data-shapes="{html.escape(" ".join(plan.shapes))}"'
    return stamp_attrs(html_frag, attrs)


_CLASS_TOKEN_RE = re.compile(r"[A-Za-z][\w-]*")
_NUMBER_RE = re.compile(r'<div class="slide-number">[^<]*</div>')


def variant_attrs(directives: dict) -> tuple[str, str | None]:
    """
    The slide div's attributes for ``<!-- class: … -->`` and
    ``<!-- background: … -->``, and the background that was refused, if one
    was.

    A class is one or more names a theme can key rules on (``data-class``);
    anything that is not a plain name is left out.  A background is a
    colour, checked by slides/colours.py, and arrives as ``--p-slide-bg``
    for the stylesheet's rule to paint.
    """
    attrs, refused = "", None
    names = [t for t in directives.get("class", "").split()
             if _CLASS_TOKEN_RE.fullmatch(t)]
    if names:
        attrs += f' data-class="{html.escape(" ".join(names))}"'
    background = directives.get("background", "")
    if background:
        if colours.is_colour(background):
            attrs += (f' data-background'
                      f' style="--p-slide-bg:{colours.safe(background)}"')
        else:
            refused = background
    return attrs, refused


def furnish(html_frag: str, footer: str, number: bool) -> str:
    """
    Put the deck's footer on the slide, and take its number off if asked.

    Done here, on the finished fragment, for the same reason the stamps are:
    a layout cannot be added that forgets either.  The footer goes in as the
    slide div's last child, so it sits with the number and the progress bar.
    """
    if not number:
        html_frag = _NUMBER_RE.sub("", html_frag, count=1)
    if footer:
        end = html_frag.rfind("</div>")
        if end != -1:
            html_frag = (html_frag[:end]
                         + f'<div class="slide-footer">{html.escape(footer)}</div>'
                         + html_frag[end:])
    return html_frag


def stamp_step(html_frag: str, step: int, steps: int) -> str:
    """
    Say which of a slide's reveal steps this copy is.

    Only ever written on a slide that has more than one, so a deck that
    reveals nothing carries not one attribute it did not carry before.  A
    theme can read it — ``[data-step] .not-yet`` is how a house style dims
    what has not arrived instead of hiding it.
    """
    return stamp_attrs(
        html_frag, f' data-step="{step}" data-steps="{steps}"')
