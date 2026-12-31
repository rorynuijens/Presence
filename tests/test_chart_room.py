"""A chart gets the room that the theme's own words leave it."""

import pytest

from presence.model import parse_deck
from presence.slides import chart_measure
from presence.slides.chart_parts import Words
from presence.slides.css import build_css
from presence.slides.html import deck_to_html
from presence.slides.pagination import fragmented_slides, measure_folds, walk_boxes
from presence.slides.sources import SourcePolicy
from presence.slides.theme_loader import CITY_THEMES_DIR, load_theme_from_dir
from presence.slides.themes import ASPECT_RATIOS, BUILTIN_THEMES
from presence.slides.worker import TookTooLong

SHIPPED = BUILTIN_THEMES | {
    folder.name: load_theme_from_dir(folder)
    for folder in CITY_THEMES_DIR.iterdir() if (folder / "theme.json").exists()}

CHART = "<!-- chart: bars -->\n| Year | Home |\n|--|--|\n| 2023 | 13 |\n| 2024 | 14 |"
SLIDES = [f"# Our plan\n\n{CHART}", f"# Our plan\n\nOnly a short line.\n\n{CHART}",
          f"## Our plan\n\nOnly a short line.\n\n{CHART}",
          f"# Our plan\n\n- one\n- two\n- three\n\n{CHART}",
          f"# A longer heading that will take two lines on a slide\n\n{CHART}"]
SOURCES = SourcePolicy(None, extra_roots=[CITY_THEMES_DIR])


def laid_out(css: str, size: tuple[int, int], words: Words):
    weasyprint = pytest.importorskip("weasyprint")
    page, _info = deck_to_html(
        parse_deck("\n\n---\n\n".join(["# Cover", *SLIDES])), css, None,
        width=size[0], height=size[1], sources=SOURCES, words=words)
    return weasyprint.HTML(string=page, url_fetcher=SOURCES.fetcher()).render()


@pytest.mark.parametrize("ratio", ASPECT_RATIOS)
@pytest.mark.parametrize("slug", sorted(SHIPPED))
def test_a_chart_fits_in_every_theme_that_ships(slug, ratio):
    size = ASPECT_RATIOS[ratio]
    css = build_css(SHIPPED[slug], *size, None)
    words = chart_measure.measure(css, size, "", SOURCES)
    assert words != Words()                         # it really was measured
    assert 0.7 < words.room < 0.85                  # and the slide, not a strip on it
    document = laid_out(css, size, words)
    beside = [box for box in walk_boxes(document.pages[4]._page_box)
              if getattr(box, "element_tag", "") == "div"
              and box.element.get("class") == "two-col"]
    assert beside, "three bullets and a chart are side by side in every theme"
    pages = list(range(len(SLIDES) + 1))
    assert len(document.pages) == len(pages)
    assert not fragmented_slides(document, pages)
    assert measure_folds(document, len(pages))[1:] == [None] * len(SLIDES)
    # One line of heading has the height of one, whatever hangs in the margin.
    for box in walk_boxes(document.pages[1]._page_box):
        if getattr(box, "element_tag", "") == "h1" and hasattr(box, "margin_height"):
            assert box.margin_height() <= words.headings[0].one * size[1] + 1


# ── When it is measured ──────────────────────────────────────────────────────

class _Asked:
    """A worker that counts, and does what it is told to."""

    def __init__(self, answer):
        self.answer, self.times = answer, 0

    def call(self, *_args, **_how):
        self.times += 1
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


@pytest.fixture(autouse=True)
def nothing_known(monkeypatch):
    monkeypatch.setattr(chart_measure, "_known", type(chart_measure._known)())


def ask(worker, text: str = SLIDES[0], css: str = "p {}") -> Words:
    return chart_measure.words_of(parse_deck(text), css, (1280, 720), "",
                                  SOURCES, worker)


def test_a_stylesheet_is_measured_once():
    worker = _Asked(Words(room=0.5))
    assert ask(worker) == ask(worker) == Words(room=0.5)
    assert worker.times == 1
    ask(worker, css="p { margin: 0 }")
    assert worker.times == 2


def test_a_deck_without_a_chart_is_not_measured():
    worker = _Asked(Words(room=0.5))
    assert ask(worker, "# A\n\n```\n<!-- chart: bars -->\n```") == Words()
    assert worker.times == 0


@pytest.mark.parametrize("problem", [TookTooLong(), RuntimeError(), ValueError()])
def test_a_theme_that_cannot_be_measured_is_still_drawn(problem):
    assert ask(_Asked(problem)) == Words()


# ── The picture while typing ─────────────────────────────────────────────────

def test_a_page_without_its_stylesheet_has_the_charts_colours():
    css = build_css(BUILTIN_THEMES["light"], 1280, 720, None)
    lines = "<!-- chart: lines -->\n| a | b |\n|--|--|\n| x | 1 |\n| y | 2 |"
    page, _info = deck_to_html(parse_deck(lines), "", None, look=css)
    assert f'color="{BUILTIN_THEMES["light"].accent}"' in page
