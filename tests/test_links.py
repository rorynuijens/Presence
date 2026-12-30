"""Where the links on a slide go, in a PDF that has no folder of its own."""

import pytest

from presence.model import parse_deck
from presence.slides import links
from presence.slides.diagnostics import build_warnings
from presence.slides.html import deck_to_html
from presence.slides.renderer import render_slide_content


@pytest.mark.parametrize("written, goes", [
    ("https://example.org/a", "https://example.org/a"),
    ("mailto:me@example.org", "mailto:me@example.org"),
    ("www.example.org/a", "https://www.example.org/a"),
    ("//example.org", "https://example.org"),
    ("#top", "#top"),
    ("budget.xlsx", None),
    ("../budget.xlsx", None),
    ("/home/someone/budget.xlsx", None),
    ("C:/budget.xlsx", None),
    ("http://[", None),
])
def test_an_address_is_completed_or_refused(written, goes):
    assert links.complete(written) == goes


def test_a_link_to_a_file_keeps_only_its_words():
    page = render_slide_content("See [the *sheet*](budget.xlsx) and [us](www.a.org).")
    assert "See the <em>sheet</em> and" in page
    assert "budget" not in page
    assert 'href="https://www.a.org"' in page


def test_no_pdf_names_the_writers_folders(tmp_path):
    """#97: it went in as file:///home/…/budget.xlsx."""
    weasyprint = pytest.importorskip("weasyprint")
    page, info = deck_to_html(parse_deck(
        "# One\n\nme\n\n---\n\n## Two\n\n[sheet](my%20budget.xlsx) [us](www.a.org)\n"
        "[again](my%20budget.xlsx)\n"), "", None, base_url=str(tmp_path))
    pdf = weasyprint.HTML(string=page, base_url=str(tmp_path)).write_pdf(
        uncompressed_pdf=True)
    assert b"file:" not in pdf and tmp_path.name.encode() not in pdf
    assert b"https://www.a.org" in pdf
    warning, = build_warnings(info, ())
    assert "“my budget.xlsx” on slide 2" in warning


def test_a_block_of_code_keeps_its_first_indent():
    """#98: the first line moved to the left, and the rest stayed."""
    page = render_slide_content("```python\n    a = 1\n    b = 2\n```\n")
    code = page[page.index("<pre"):]
    assert "\n    " in code
    first = code.split("\n")[0]
    assert "    " in first
