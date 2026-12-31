"""
chart_measure.py — How much of a slide a theme's words take.

A chart has to have a height before its slide is laid out, so what the words
above it take is worked out from how tall one line of each kind is.  That is
the theme's: its headings can be half as tall again as another's, with an
ornament under them.  So a small deck is laid out once for each stylesheet,
measured, and remembered.

Like all drawing it is done in a worker (decision 0033).  A theme that cannot
be measured gets the measures of the built-in one.  No GTK.
"""

from __future__ import annotations

import hashlib
import threading
from collections import OrderedDict
from typing import TYPE_CHECKING

from . import limits
from .chart import without_marks
from .chart_parts import Taken, Words
from .html import deck_to_html
from .pagination import walk_boxes
from .sources import SourcePolicy
from .worker import Stopped, TookTooLong, Worker

if TYPE_CHECKING:
    from ..model import Deck

#: One slide for each kind of line, after a cover, which has a look of its own.
_SAMPLE = """\
# Cover

---

# Words

---

## Words

---

### Words

---

Words

---

- Words
- Words
"""
_KINDS = ("h1", "h2", "h3", "p", "li")
#: How many stylesheets are remembered.
_KEPT = 32
#: What stays free under a chart, with the space above it, of a slide's height.
_CLEAR = 0.025

_known: OrderedDict[tuple, Words] = OrderedDict()
_lock = threading.Lock()


def words_of(deck: Deck, css: str, size: tuple[int, int], base_url: str,
             sources: SourcePolicy, worker: Worker | None = None) -> Words:
    """
    How much the words of *deck* take on slides of *size* styled by *css*.

    Only looked into for a deck that has a chart.  *worker* measures; without
    one, a new one does.
    """
    if not any(without_marks(slide.cleaned)[1] for slide in deck.slides):
        return Words()
    key = hashlib.sha256(css.encode()).digest(), size, base_url
    with _lock:
        if key in _known:
            _known.move_to_end(key)
            return _known[key]
    mine = worker or Worker()
    try:
        found = mine.call(measure, css, size, base_url, sources.offline(),
                          stall=limits.LIVE_SECONDS, in_all=limits.LIVE_SECONDS)
    except Stopped:
        raise
    except (TookTooLong, RuntimeError, ValueError, OSError):
        found = Words()         # drawing the deck will say what is wrong
    finally:
        if worker is None:
            mine.stop()
    with _lock:
        _known[key] = found
        while len(_known) > _KEPT:
            _known.popitem(last=False)
    return found


def measure(css: str, size: tuple[int, int], base_url: str,
            sources: SourcePolicy) -> Words:
    """The measures themselves.  Called in a worker."""
    import weasyprint

    from ..model import parse_deck
    page, _info = deck_to_html(parse_deck(_SAMPLE), css, None, width=size[0],
                               height=size[1], sources=sources)
    document = weasyprint.HTML(string=page, base_url=base_url,
                               url_fetcher=sources.fetcher()).render()
    found: dict[str, Taken] = {}
    room, lists, on_cover = 1.0, 0.0, True
    for sheet in document.pages:
        for box in walk_boxes(sheet._page_box):
            element = getattr(box, "element", None)
            if element is None or not hasattr(element, "get"):
                continue
            if "::" in (box.element_tag or ""):
                continue                # a strip or an ornament on the element
            classes = (element.get("class") or "").split()
            if "slide" in classes:
                on_cover = "title-slide" in classes
                if not on_cover:
                    room = min(room, box.height / size[1] - _CLEAR)
            elif on_cover or element.get("data-src-line") is None:
                continue
            elif element.tag == "ul":
                lists = box.margin_height() / size[1]
            elif element.tag in _KINDS and element.tag not in found:
                lines = [b.height for b in walk_boxes(box)
                         if type(b).__name__ == "LineBox"]
                found[element.tag] = Taken(
                    box.margin_height() / size[1],
                    max(lines, default=0.0) / size[1])
    if set(found) != set(_KINDS):
        return Words()
    return Words(room, (found["h1"], found["h2"], found["h3"]), found["p"],
                 found["li"], max(0.0, lists - 2 * found["li"].one))
