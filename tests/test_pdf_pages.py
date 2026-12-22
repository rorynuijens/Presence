"""
test_pdf_pages.py — one parsed PDF, drawn a page at a time.

The presenter and the audience screen share a ``PdfPages`` for the length of
a talk, where each picture used to parse the whole deck again.  What it draws
must be exactly what the one-shot renderer draws, and a deck it cannot read
must draw nothing rather than raise into the talk.
"""
import io
import threading

import pytest

pytest.importorskip("weasyprint")
pytest.importorskip("cairo")

from presence.model import Deck  # noqa: E402
from presence.slides.thumbnails_render import PdfPages, render_page_png  # noqa: E402



def _pixels(png: bytes):
    """What a PNG shows, however it was compressed."""
    from PIL import Image

    image = Image.open(io.BytesIO(png)).convert("RGB")
    return image.size, image.tobytes()


DECK = "\n\n---\n\n".join(f"# Slide {i}\n\nSome words." for i in range(4))


@pytest.fixture(scope="module")
def deck_pdf():
    import weasyprint
    from presence.converter import Converter
    from presence.slides.frontmatter import parse_frontmatter
    from presence.slides.html import deck_to_html
    from presence.slides.splitter import split_slides
    from pathlib import Path

    meta, body = parse_frontmatter(DECK)
    ctx = Converter(theme="light")._render_context(meta, Path("/tmp"))
    html, _info = deck_to_html(Deck.from_slides(split_slides(body), meta),
                                    ctx.css, None,
                                    width=ctx.width, height=ctx.height,
                                    theme_bg=ctx.theme_bg)
    return weasyprint.HTML(string=html).write_pdf()


def test_it_draws_what_the_one_shot_renderer_draws(deck_pdf):
    pages = PdfPages(deck_pdf)
    if pages.n_pages == 0:
        pytest.skip("Poppler is not available")
    assert pages.n_pages == 4
    for index in range(4):
        assert (_pixels(pages.render(index, 320))
                == _pixels(render_page_png(deck_pdf, index, 320)))


def test_render_many_follows_the_page_list(deck_pdf):
    pages = PdfPages(deck_pdf)
    if pages.n_pages == 0:
        pytest.skip("Poppler is not available")
    assert pages.render_many([2, 0], 200) == [pages.render(2, 200),
                                              pages.render(0, 200)]


def test_out_of_range_and_unreadable_draw_nothing(deck_pdf, tmp_path):
    pages = PdfPages(deck_pdf)
    assert pages.render(-1, 200) is None
    assert pages.render(99, 200) is None
    assert PdfPages(None).n_pages == 0
    assert PdfPages(b"not a pdf").render(0, 200) is None
    assert PdfPages.from_path(tmp_path / "missing.pdf").n_pages == 0


def test_closing_lets_the_document_go(deck_pdf):
    pages = PdfPages(deck_pdf)
    pages.close()
    assert pages.n_pages == 0
    assert pages.render(0, 200) is None


def test_two_threads_draw_one_document(deck_pdf):
    """The audience screen pre-renders on a thread while the presenter draws."""
    pages = PdfPages(deck_pdf)
    if pages.n_pages == 0:
        pytest.skip("Poppler is not available")
    expected = [pages.render(i, 160) for i in range(4)]
    results: list = []

    def draw():
        results.append([pages.render(i, 160) for i in range(4)])

    threads = [threading.Thread(target=draw) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results == [expected] * 4
