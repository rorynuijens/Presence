"""Tables drawn as charts: which ones, what they say, and what is refused."""

import re
import subprocess

import pytest

from presence.model import parse_deck
from presence.slides import chart, colours, chart_colours
from presence.slides.chart import BARS, LINES, SHARES, STACKED
from presence.slides.chart_html import _parts, draw
from presence.slides.chart_parts import Room, ticks_for
from presence.slides.css import build_css
from presence.slides.diagnostics import build_warnings
from presence.slides.html import deck_to_html
from presence.slides.renderer import render_slide_content
from presence.slides.theme_loader import CITY_THEMES_DIR, load_theme_from_dir
from presence.slides.themes import BUILTIN_THEMES


def table(*rows: str, head: str = "Year | Visitors") -> str:
    columns = head.count("|") + 1
    return "\n".join([head, "|".join(["--"] * columns), *rows])


def read(text: str, kind: str = BARS, lang: str = "") -> chart.Chart:
    tokens = chart.tables(chart._md.parse(text))
    return chart.read(tokens[0], kind, lang)


def why_not(text: str, lang: str = "") -> str:
    reason, = chart.problems(text, lang)
    return reason


# ── Which tables ─────────────────────────────────────────────────────────────

def test_only_the_table_below_the_comment_is_drawn():
    page = render_slide_content(
        f"<!-- chart: bars -->\n{table('2024 | 3')}\n\n{table('2025 | 4')}")
    assert page.count('class="chart"') == 1
    assert page.count("<table") == 2
    assert "<!--" not in page and "&lt;!--" not in page


def test_a_comment_in_code_asks_for_nothing():
    text = f"```\n<!-- chart: bars -->\n```\n\n{table('2024 | 3')}"
    assert 'class="chart"' not in render_slide_content(text)
    assert chart.problems(text) == ()


def test_a_deck_without_charts_is_untouched():
    text = f"A chart of nothing\n\n{table('2024 | 3')}"
    assert chart.without_marks(text) == (text, {})
    assert "chart" not in render_slide_content(text).replace("A chart", "")


def test_the_comment_is_no_word_of_the_slide():
    deck = parse_deck(f"# A\n\nb\n\n---\n\n<!-- chart: pies -->\n{table('2024 | 3')}")
    page, _info = deck_to_html(deck, "", None)
    assert "pies" not in page


def test_a_chart_keeps_its_line():
    page = render_slide_content(
        f"## T\n\n<!-- chart: bars -->\n\n{table('2024 | 3')}", line_offset=10)
    assert 'data-chart="bars" data-shape="up" data-src-line="14"' in page


def test_a_chart_in_a_column_is_drawn():
    deck = parse_deck(f"## T\n\nwords\n\n|||\n\n<!-- chart: lines -->\n"
                      f"{table('2024 | 3', '2025 | 4')}")
    assert 'data-chart="lines"' in deck_to_html(deck, "", None)[0]


# ── Numbers ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("cells, lang, values", [
    (["12", "-4", "−5", ""], "", [12, -4, -5, None]),
    (["€ 1,200", "€ 950.50"], "", [1200, 950.5]),
    (["€1.200,50", "€3"], "", [1200.5, 3]),
    (["1.234"], "nl", [1234]),
    (["1.234"], "en-GB", [1.234]),
    (["1.234"], "", [1.234]),
    (["1,234"], "", [1234]),
    (["1,5", "1.234"], "", [1.5, 1234]),
    (["0.125"], "nl", [0.125]),
    (["1 234 567", "2’000"], "", [1234567, 2000]),
    (["1.234.567"], "en", [1234567]),
    (["40%", "12.5 %"], "", [40, 12.5]),
    (["-€4", "$-3", "**7** km"], "", [-4, -3, 7]),
    ([".5"], "", [0.5]),
])
def test_numbers_are_read_as_people_write_them(cells, lang, values):
    found = read(table(*(f"p{i} | {c}" for i, c in enumerate(cells))), BARS, lang)
    assert list(found.series[0].values) == values


@pytest.mark.parametrize("cell", ["many", "1.2.3,4,5", "3 of 4 in 2020x", "12-14", "1:30"])
def test_what_is_not_a_number_is_said(cell):
    reason = why_not(f"<!-- chart: bars -->\n{table(f'a | {cell}')}")
    assert cell in reason and "Visitors" in reason


# ── What cannot be drawn ─────────────────────────────────────────────────────

@pytest.mark.parametrize("text, said", [
    ("<!-- chart: bars -->\nwords", "no table"),
    (f"<!-- chart: pies -->\n{table('a | 1')}", "“pies”"),
    ("<!-- chart: bars -->\n" + table(), "at least one row"),
    ("<!-- chart: bars -->\n" + table("a | "), "no numbers"),
    ("<!-- chart: shares -->\n" + table("a | -1", "b | 2"), "less than zero"),
    ("<!-- chart: shares -->\n" + table("a | 0"), "add up to zero"),
    ("<!-- chart: shares -->\n" + table("a | 1 | 2", head="a | b | c"),
     "exactly one"),
    ("<!-- chart: shares -->\n" + table(*(f"{i} | 1" for i in range(7))), "7 rows"),
    ("<!-- chart: bars -->\n" + table("a|1|2|3|4|5", head="a|b|c|d|e|f"),
     "5 columns"),
])
def test_a_table_that_cannot_be_drawn_says_why(text, said):
    assert said in why_not(text)
    assert 'class="chart"' not in render_slide_content(text)


def test_the_reason_reaches_the_problem_list():
    deck = parse_deck(f"# A\n\nb\n\n---\n\n## B\n\n<!-- chart: bars -->\n"
                      f"{table('2024 | many')}")
    page, info = deck_to_html(deck, "", None)
    warning, = build_warnings(info, ())
    assert warning.startswith("The chart on slide 2 could not be drawn: “many”")
    assert "<table" in page


# ── What is drawn ────────────────────────────────────────────────────────────

ROOM = Room(1075, 720)


def cells_of(page: str) -> list[str]:
    return re.findall(r'<td role="cell"', page)


@pytest.mark.parametrize("kind", [BARS, STACKED, LINES, SHARES])
def test_every_cell_is_still_in_the_table(kind):
    found = read(table("2024 | € 310", "2025 | € 480"), kind)
    page = re.sub("<title>.*?</title>", "", draw(found, ROOM, 3))
    assert len(cells_of(page)) == 2
    for word in ("Year", "Visitors", "2024", "2025", "€ 310", "€ 480"):
        assert page.count(f">{word}<") == 1, word
    assert page.count('scope="row"') == 2 and page.count('scope="col"') == 2


def test_bars_lie_down_when_their_names_are_long():
    long = "Nobody in the whole team has ever used it"
    assert 'data-shape="across"' in draw(
        read(table(*(f"{long} {i} | {i}" for i in range(1, 5)))), ROOM)
    assert 'data-shape="up"' in draw(read(table("a | 1", "b | 2")), ROOM)


def test_many_bars_get_an_axis():
    page = draw(read(table(*(f"{1990 + i} | {i * 10}" for i in range(24)))), ROOM)
    assert "chart-tick" in page


def test_a_missing_number_breaks_the_line():
    page = draw(read(table("a | 1", "b | 2", "c |", "d | 3", "e | 4"), LINES), ROOM)
    assert page.count("<polyline") == 2


def test_only_custom_properties_are_inline():
    for kind in (BARS, LINES, SHARES):
        page = draw(read(table("2024 | 3", "2025 | 4"), kind), ROOM)
        for style in re.findall(r'style="([^"]*)"', page):
            assert all(part.startswith("--p-chart-") for part in style.split(";"))


def test_words_from_a_table_are_escaped():
    page = render_slide_content(
        "<!-- chart: shares -->\n" + table("&lt;script&gt; | 1", 'b"c | 2'))
    assert "<script" not in page and "&lt;script&gt;" in page


@pytest.mark.parametrize("low, high", [(0, 1), (0, 720), (-4, 18), (9.8, 10.9),
                                       (5, 5), (0, 1e12), (0, 0.003)])
def test_the_axis_has_round_numbers_around_the_data(low, high):
    ticks = ticks_for(low, high)
    assert ticks[0] <= low and ticks[-1] >= high and 2 <= len(ticks) <= 8


def test_awkward_numbers_are_still_drawn():
    for rows in (["a | 0", "b | 0"], ["a | -3", "b | -5"], ["a | 1e"],
                 ["a | 5"], [f"a | {'9' * 25}", "b | 1"]):
        for kind in (BARS, LINES):
            assert "nan" not in render_slide_content(
                f"<!-- chart: {kind} -->\n{table(*rows)}")


# ── Colours ──────────────────────────────────────────────────────────────────

THEMES = BUILTIN_THEMES | {
    folder.name: load_theme_from_dir(folder)
    for folder in CITY_THEMES_DIR.iterdir() if (folder / "theme.json").exists()}


@pytest.mark.parametrize("slug", sorted(THEMES))
def test_every_theme_has_colours_that_can_be_told_apart(slug):
    t = THEMES[slug]
    for bg, fg in ((t.bg, t.fg), (t.title_bg, t.title_fg)):
        found = chart_colours.chart_colours(t.accent, t.resolved_accent2, fg, bg)
        assert len(found) == chart_colours.COLOURS
        for colour in found:
            assert colours.contrast_ratio(colour, bg) >= chart_colours.VISIBLE
            assert colours.contrast_ratio(chart_colours.ink_on(colour), colour) >= 4.5
        apart = [chart_colours.difference(a, b) for i, a in enumerate(found[:4])
                 for b in found[i + 1:4]]
        assert min(apart) >= 0.05


def test_a_drawing_has_the_colours_of_its_slide():
    css = build_css(BUILTIN_THEMES["light"], 1280, 720, None)
    plain, dark = chart_colours.colours_in(css), chart_colours.colours_in(css, "dark")
    assert plain[0] == BUILTIN_THEMES["light"].accent
    assert dark[1] != plain[1]
    text = f"<!-- chart: lines -->\n{table('a | 1', 'b | 2')}"
    page, _ = deck_to_html(parse_deck(text), css, None)
    assert f'color="{plain[0]}"' in page


def test_a_theme_can_change_them():
    css = build_css(BUILTIN_THEMES["light"], 1280, 720, None)
    ours = chart_colours.colours_in(css + ":root { --p-chart-1: #123456; }")
    assert ours[0] == "#123456"
    assert chart_colours.colours_in(css + ':root { --p-chart-1: "><b>; }') == \
        chart_colours.colours_in(css)


# ── For a screen reader ──────────────────────────────────────────────────────

def test_the_pdf_has_the_table(tmp_path):
    weasyprint = pytest.importorskip("weasyprint")
    css = build_css(BUILTIN_THEMES["light"], 1280, 720, None)
    rows = "\n".join(f"| {1990 + i} | {i * 10 + 7} |" for i in range(24))
    page, _ = deck_to_html(parse_deck(
        f"# A\n\nb\n\n---\n\n## B\n\n<!-- chart: bars -->\n"
        f"| Year | Visitors |\n|--|--|\n{rows}\n"), css, None)
    pdf = tmp_path / "a.pdf"
    weasyprint.HTML(string=page).write_pdf(pdf, pdf_variant="pdf/ua-1")
    try:
        said = subprocess.run(["pdfinfo", "-struct-text", pdf], check=True,
                              capture_output=True, text=True).stdout
    except FileNotFoundError:
        pytest.skip("no pdfinfo")
    # Also the numbers that are only on the axis for whoever sees it.
    for word in ("Table", "TH", '"1990"', '"2013"', '"7"', '"237"', '"Visitors"'):
        assert word in said, word


# ── What stands out ──────────────────────────────────────────────────────────

THREE = ("a | 1 | 2", "b | 3 | 4")


@pytest.mark.parametrize("rows, head, strong, points", [
    (("a | 1 | 2", "**b** | 3 | 4"), "x | y | z", {(0, 1), (1, 1)}, {1}),
    (("a | 1 | **2**", "b | 3 | 4"), "x | y | z", {(1, 0)}, {0}),
    (THREE, "x | y | **z**", {(1, 0), (1, 1)}, set()),
    (THREE, "x | y | z", set(), set()),
    (THREE, "x | **y** | **z**", set(), set()),            # all of it: nothing
    (("a | 1 | 2", "**b** | | "), "x | y | z", set(), set()),
])
def test_what_is_bold_stands_out(rows, head, strong, points):
    found = read(table(*rows, head=head))
    assert found.strong == strong and found.strong_points == points


@pytest.mark.parametrize("kind", [BARS, STACKED, LINES, SHARES])
def test_only_a_chart_with_something_bold_is_marked(kind):
    head = "x | y" if kind == SHARES else "x | y | z"
    more = "" if kind == SHARES else " | 5"
    plain = draw(read(table(f"a | 1{more}", f"b | 2{more}", head=head), kind), ROOM)
    bold = draw(read(table(f"a | 1{more}", f"**b** | 2{more}", head=head), kind), ROOM)
    assert "data-marked" not in plain and "data-strong" not in plain
    assert "data-marked" in bold and "data-strong" in bold
    assert "<strong>b</strong>" in bold          # never by colour alone


def test_a_name_that_stands_out_is_among_those_there_is_room_for():
    rows = [f"{1990 + i} | {i * 10}" for i in range(24)]
    rows[7] = "**1997** | 70"
    page = draw(read(table(*rows)), Room(500, 720))
    assert re.search(r'class="chart-point"[^>]*><strong>1997<', page)
    assert "chart-point chart-quiet" in page
    # The axis tells the others, but this number is written.
    assert '<span class="chart-value"><strong>70</strong>' in page


# ── Stacked bars ─────────────────────────────────────────────────────────────

def totals_of(page: str) -> list[str]:
    return re.findall(r'class="chart-total"[^>]*>([^<]*)<', page)


@pytest.mark.parametrize("rows, said", [
    (["a | €1.200,50 | €3"], ["€1.203,50"]),
    (["a | 1200 | 300", "b | 5 | 6"], ["1500", "11"]),
    (["a | 1 200 | 300"], ["1 500"]),
    (["a | 800 | 300"], ["1,100"]),
    (["a | €8 | 30%"], []),                                # cannot be added up
    (["a | 40% | 60%", "b | 30% | 70%"], []),              # says so already
    (["a | 4 | "], ["4"]),
])
def test_a_stacked_bar_has_a_total(rows, said):
    page = draw(read(table(*rows, head="x | y | z"), STACKED), ROOM)
    assert totals_of(page) == said


def test_the_parts_of_a_bar_follow_each_other():
    chart_ = read(table("a | 3 | 0 | 5", head="x | p | q | r"), STACKED)
    assert _parts(chart_, 0) == [(0, 3, False), (3, 3, False), (3, 8, True)]


def test_stacked_bars_lie_down_with_long_names():
    long = "Nobody in the whole team has ever used it"
    page = draw(read(table(*(f"{long} {i} | 4 | 5" for i in range(4)),
                           head="x | y | z"), STACKED), ROOM)
    assert 'data-shape="across"' in page and totals_of(page) == ["9"] * 4


def test_a_part_below_zero_is_refused():
    assert "less than zero" in why_not(
        "<!-- chart: stacked -->\n" + table("a | -1 | 2", head="x | y | z"))


def test_one_column_has_nothing_to_stack():
    assert 'data-chart="bars"' in draw(read(table("a | 1"), STACKED), ROOM)


def test_awkward_stacks_are_still_drawn():
    for rows in (["a | 0 | 0"], ["a | | 0"], [f"a | {'9' * 25} | 1"]):
        page = draw(read(table(*rows, head="x | y | z"), STACKED), ROOM)
        assert "nan" not in page and "inf" not in page


# ── Beside the words ─────────────────────────────────────────────────────────

ASKED = "<!-- chart: bars -->\n" + table("2024 | 3", "2025 | 4")
BULLETS = "- one\n- two\n- three"


def slide(text: str) -> str:
    return deck_to_html(parse_deck(f"# Cover\n\n---\n\n{text}"), "", None)[0]


def test_words_make_room_for_a_chart():
    page = slide(f"## T\n\n{ASKED}\n\n{BULLETS}")
    heading, words, drawn = (page.index(x) for x in ("<h2", "<ul", 'class="chart"'))
    assert heading < page.index('class="two-col"') < words < drawn
    height = re.search(r"--p-chart-height:(\d+)px", page)
    assert height and int(height.group(1)) > 400
    # Still known by the lines they were written on.
    assert 'data-chart="bars" data-shape="up" data-src-line="7"' in page
    assert '<ul data-src-line="12">' in page


@pytest.mark.parametrize("text", [
    f"## T\n\n{ASKED}",
    f"## T\n\nOne short line.\n\n{ASKED}",
    f"## T\n\n{BULLETS}\n\n{ASKED}\n\n{ASKED}",
    f"## T\n\n{BULLETS}\n\n```\ncode\n```\n\n{ASKED}",
    "## T\n\n" + "- a line of words that goes on for a while\n" * 14 + f"\n{ASKED}",
    f"## T\n\n{BULLETS}\n\n<!-- chart: bars -->\n"
    + table(*(f"{i} | {i}" for i in range(20))),
    f"## T\n\n{BULLETS}\n\n<!-- chart: shares -->\n"
    + table("A name that is much too long for half a slide | 3", "b | 4"),
    f"## T\n\n{BULLETS}\n\n{ASKED}\n\n![a](a.png)",
])
def test_a_chart_stays_below_when_that_is_better(text):
    page = slide(text)
    assert 'class="chart"' in page and "two-col" not in page
