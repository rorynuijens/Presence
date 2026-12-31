"""
stops.py — Slides and reveal steps, as presses of the advance key.
"""

from __future__ import annotations

from ..i18n import _


def running_order(slide_info: list) -> list[int]:
    """The slides of the talk, and after them the skipped ones."""
    return sorted(range(len(slide_info)),
                  key=lambda index: bool(slide_info[index].get("skipped")))


def talk_numbers(slide_info: list) -> dict[int, int]:
    """The number each slide of the talk has in it.  A skipped one has none."""
    in_talk = [index for index, info in enumerate(slide_info)
               if not info.get("skipped")]
    return {index: number for number, index in enumerate(in_talk, start=1)}


def stops_from(slide_info: list) -> tuple[list[tuple[int, int]], list[int]]:
    """
    Every stop of the talk: which slide it belongs to, and its PDF page.

    A stop is a press of the advance key.  Nearly always that is a slide,
    but a slide with reveal steps has one stop per step and the audience
    screen has a page for each, so navigation counts stops and everything
    that describes the talk — the script, the schedule, the dots — keeps
    counting slides.

    The skipped slides come after the whole talk, here as in the PDF.

    A build made before slides carried a page index gives no pages at all;
    the slideshow then falls back to one page per slide, which is what that
    build assumed anyway.
    """
    if not all(info.get("page_index") is not None for info in slide_info):
        return ([(index, 0) for index in running_order(slide_info)],
                list(range(len(slide_info))))

    stops: list[tuple[int, int]] = []
    pages: list[int] = []
    for index in running_order(slide_info):
        info = slide_info[index]
        for step, page in enumerate(info.get("step_pages")
                                    or [info["page_index"]]):
            stops.append((index, step))
            pages.append(page)
    return stops, pages


def slide_title(info: dict, index: int) -> str:
    """What slide *index* is called: its title, or its number without one."""
    return info.get("title") or _("Slide {number}").format(number=index + 1)


class Route:
    """
    Which stop comes after which.

    The talk runs through its own stops and never reaches a skipped slide.
    Picking one from the overview is a side step: the way on, and the way
    back, start from where the talk was.
    """

    def __init__(self, slide_info: list) -> None:
        self.stops, self.pages = stops_from(slide_info)
        self.numbers = talk_numbers(slide_info)
        self._first: dict[int, int] = {}
        self._steps: dict[int, int] = {}
        for pos, (slide, _step) in enumerate(self.stops):
            self._first.setdefault(slide, pos)
            self._steps[slide] = self._steps.get(slide, 0) + 1
        self._talk_stops = sum(self._steps[slide] for slide in self.numbers)
        #: The stop the talk has got to, whatever is on screen.
        self.place = 0

    def arrive(self, pos: int) -> None:
        """Stop *pos* is on screen."""
        if pos < self._talk_stops:
            self.place = pos

    @property
    def slide(self) -> int:
        """The slide the talk has got to."""
        return self.stops[self.place][0]

    @property
    def last_slide(self) -> int:
        """Where the last slide of the talk begins."""
        return self._first[self.stops[self._talk_stops - 1][0]]

    def first_stop(self, slide: int) -> int:
        """Where slide *slide* begins."""
        return self._first[slide]

    def steps_of(self, slide: int) -> int:
        """How many stops slide *slide* takes."""
        return self._steps.get(slide, 0)

    def _within(self, pos: int, by: int) -> bool:
        """Whether *by* stops from *pos* is still the same slide."""
        other = pos + by
        return (0 <= other < len(self.stops)
                and self.stops[other][0] == self.stops[pos][0])

    def after(self, pos: int) -> int:
        """The stop after *pos*, or *pos* itself at the end of the talk."""
        if pos >= self._talk_stops:
            if self._within(pos, 1):
                return pos + 1
            pos = self.place
        return min(pos + 1, self._talk_stops - 1)

    def before(self, pos: int) -> int:
        """The stop before *pos*, or where the talk was."""
        if pos >= self._talk_stops:
            return pos - 1 if self._within(pos, -1) else self.place
        return max(0, pos - 1)

    def slide_after(self, pos: int) -> int:
        """Where the next slide begins, past what this one still holds back."""
        at = pos if pos < self._talk_stops else self.place
        slide = self.stops[at][0]
        following = self._first[slide] + self._steps[slide]
        if following < self._talk_stops:
            return following
        return self._first[slide]

    def slide_before(self, pos: int) -> int:
        """
        The top of this slide, or of the one before it.

        Where Left walks back through the reveals, Up leaves them: a speaker
        going back a slide wants the slide, not its last step.
        """
        first = self._first[self.stops[pos][0]]
        if pos != first:
            return first
        if pos >= self._talk_stops:
            return self.place
        return self._first[self.stops[max(0, pos - 1)][0]]
