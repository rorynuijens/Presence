"""
stops.py — Slides and reveal steps, as presses of the advance key.
"""

from __future__ import annotations

from ..i18n import _


def stops_from(slide_info: list) -> tuple[list[tuple[int, int]], list[int]]:
    """
    Every stop of the talk: which slide it belongs to, and its PDF page.

    A stop is a press of the advance key.  Nearly always that is a slide,
    but a slide with reveal steps has one stop per step and the audience
    screen has a page for each, so navigation counts stops and everything
    that describes the talk — the script, the schedule, the dots — keeps
    counting slides.

    A build made before slides carried a page index gives no pages at all;
    the slideshow then falls back to one page per slide, which is what that
    build assumed anyway.
    """
    if not all(info.get("page_index") is not None for info in slide_info):
        return ([(index, 0) for index in range(len(slide_info))],
                list(range(len(slide_info))))

    stops: list[tuple[int, int]] = []
    pages: list[int] = []
    for index, info in enumerate(slide_info):
        for step, page in enumerate(info.get("step_pages")
                                    or [info["page_index"]]):
            stops.append((index, step))
            pages.append(page)
    return stops, pages


def slide_title(info: dict, index: int) -> str:
    """What slide *index* is called: its title, or its number without one."""
    return info.get("title") or _("Slide {number}").format(number=index + 1)
