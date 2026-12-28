"""
test_live_cache.py — What the live render keeps between keystrokes.

Speed must not buy a different picture.  The parsed stylesheet has to draw
what the inline one drew, a screen-sized copy may change a picture's
resolution and nothing else, and a kept frame must not outlive the files it
was drawn from.  The golden tests cover the build, not this path.
"""

import io
from pathlib import Path

import pytest

pytest.importorskip("weasyprint")

from PIL import Image, ImageChops, ImageDraw, ImageStat

from presence.converter import Converter, _base_url
from presence.model import parse_deck
from presence.slides import live
from presence.slides.html import deck_to_html
from presence.slides.pagination import measure_folds
from presence.slides.thumbnails_render import (rasterizer_available,
                                               render_page_png)

pytestmark = pytest.mark.skipif(not rasterizer_available(),
                                reason="needs Poppler and Cairo")

DECKS = Path(__file__).parent / "golden" / "decks"

@pytest.fixture(autouse=True)
def in_process(monkeypatch):
    """The window's own renderer is in a worker, where it cannot be looked at."""
    monkeypatch.setattr("presence.converter.LiveProcess", live.LiveRenderer)


BIG = "# Words\n\nBeside a photograph.\n\n![a harbour](photo.jpg)\n"


def _image(png: bytes) -> Image.Image:
    return Image.open(io.BytesIO(png)).convert("RGB")


def _difference(a: bytes, b: bytes) -> float:
    """Mean difference per channel, out of 255."""
    return max(ImageStat.Stat(ImageChops.difference(_image(a), _image(b))).mean)


def _as_before(converter, text, base, index, width):
    """The frame as it was drawn before anything was kept."""
    import weasyprint

    deck = parse_deck(text)
    ctx = converter._render_context(deck.meta, base)
    sources = converter._sources(deck.meta, base)
    page, _info = deck_to_html(
        deck, ctx.css, ctx.logo_b64, width=ctx.width, height=ctx.height, base_url=_base_url(base), only_index=index,
        sources=sources)
    document = weasyprint.HTML(
        string=page, base_url=_base_url(base),
        url_fetcher=sources.fetcher()).render()
    return (render_page_png(document.write_pdf(), 0, width),
            measure_folds(document, 1)[0])


def _photo(path: Path, colour="navy", size=(2400, 1600)) -> None:
    image = Image.new("RGB", size, colour)
    ImageDraw.Draw(image).ellipse(
        (size[0] // 4, size[1] // 4, size[0] * 3 // 4, size[1] * 3 // 4),
        fill="gold")
    image.save(path, quality=90)


@pytest.fixture
def renders(monkeypatch):
    """Counts the pages actually drawn."""
    drawn = []
    real = live.render_page_png

    def spy(*args):
        drawn.append(args)
        return real(*args)

    monkeypatch.setattr(live, "render_page_png", spy)
    return drawn


@pytest.mark.parametrize("name", sorted(p.stem for p in DECKS.glob("*.md")))
def test_every_golden_slide_looks_as_it_did(name):
    text = (DECKS / f"{name}.md").read_text(encoding="utf-8")
    converter = Converter()
    for index in range(len(parse_deck(text))):
        before, fold = _as_before(converter, text, DECKS, index, 640)
        frame = converter._render_frame(text, DECKS, index, 640)
        assert frame.fold_line == fold, index
        # Zero for words; a resampled picture moves a few levels of colour.
        assert _difference(frame.png, before) < 2.0, index


@pytest.mark.parametrize("block", ["", "{blur12}", "{sepia contain align-left}"])
def test_a_large_photograph_is_copied_and_looks_the_same(tmp_path, block):
    _photo(tmp_path / "photo.jpg")
    text = BIG.replace("(photo.jpg)", f"(photo.jpg){block}")
    converter = Converter()
    before, _fold = _as_before(converter, text, tmp_path, 0, 640)
    frame = converter._render_frame(text, tmp_path, 0, 640)

    assert _difference(frame.png, before) < 2.0
    (body, _mime), = converter._live._copies.values()
    assert Image.open(io.BytesIO(body)).width < 1000


def test_the_same_slide_is_not_drawn_twice(tmp_path, renders):
    converter = Converter()
    text = "# One\n\n---\n\n# Two\n"
    first = converter._render_frame(text, tmp_path, 0, 640)
    converter._render_frame(text, tmp_path, 1, 640)
    again = converter._render_frame(text, tmp_path, 0, 640)

    assert len(renders) == 2
    assert again.png == first.png


def test_a_picture_changed_on_disk_is_drawn_again(tmp_path):
    photo = tmp_path / "photo.jpg"
    _photo(photo, "navy")
    converter = Converter()
    first = converter._render_frame(BIG, tmp_path, 0, 640)
    _photo(photo, "darkred", size=(2401, 1600))
    second = converter._render_frame(BIG, tmp_path, 0, 640)

    assert _difference(first.png, second.png) > 5


def test_a_picture_that_arrives_later_is_shown(tmp_path):
    converter = Converter()
    without = converter._render_frame(BIG, tmp_path, 0, 640)
    _photo(tmp_path / "photo.jpg")
    with_it = converter._render_frame(BIG, tmp_path, 0, 640)

    assert _difference(without.png, with_it.png) > 5


def test_editing_a_theme_forgets_the_frames(tmp_path, renders):
    converter = Converter()
    converter._render_frame("# One\n", tmp_path, 0, 640)
    converter.invalidate_render_cache()
    converter._render_frame("# One\n", tmp_path, 0, 640)

    assert len(renders) == 2


def test_a_font_replaced_on_disk_is_used(tmp_path):
    """Fonts are read as the stylesheet is parsed, and that is kept."""
    fonts = DECKS.parent / "fonts"
    font = tmp_path / "mine.ttf"
    (tmp_path / "deck.css").write_text(
        '@font-face { font-family: Mine; src: url("mine.ttf"); }'
        '.slide p { font-family: Mine; }', encoding="utf-8")
    text = "---\ncustom_css: deck.css\n---\n\n# One\n\nMill iiii\n"
    converter = Converter()

    font.write_bytes((fonts / "LiberationSans-Regular.ttf").read_bytes())
    converter._render_frame(text, tmp_path, 0, 640)
    font.write_bytes((fonts / "LiberationMono-Regular.ttf").read_bytes())
    after = converter._render_frame(text, tmp_path, 0, 640)

    fresh, _fold = _as_before(Converter(), text, tmp_path, 0, 640)
    assert _difference(after.png, fresh) == 0


def test_a_picture_the_stylesheet_names_is_replaced_too(tmp_path):
    _photo(tmp_path / "paper.jpg", "navy")
    (tmp_path / "deck.css").write_text(
        '.slide { background-image: url("paper.jpg") !important; }', encoding="utf-8")
    text = "---\ncustom_css: deck.css\n---\n\n# One\n"
    converter = Converter()
    first = converter._render_frame(text, tmp_path, 0, 640)
    _photo(tmp_path / "paper.jpg", "darkred", size=(2401, 1600))
    second = converter._render_frame(text, tmp_path, 0, 640)

    assert _difference(first.png, second.png) > 5


def test_a_picture_the_stylesheet_names_is_not_shrunk(tmp_path):
    _photo(tmp_path / "paper.jpg")
    (tmp_path / "deck.css").write_text(
        '.slide { background-image: url("paper.jpg") !important; }', encoding="utf-8")
    text = "---\ncustom_css: deck.css\n---\n\n# One\n"
    converter = Converter()
    before, _fold = _as_before(converter, text, tmp_path, 0, 640)
    frame = converter._render_frame(text, tmp_path, 0, 640)

    assert _difference(frame.png, before) < 0.5
    assert not converter._live._copies


def test_small_and_unreadable_pictures_are_left_alone():
    small = io.BytesIO()
    Image.new("RGB", (300, 200)).save(small, "PNG")
    assert live.screen_copy(small.getvalue(), (640, 360)) is None
    assert live.screen_copy(b"<svg xmlns='http://www.w3.org/2000/svg'/>",
                            (640, 360)) is None
    assert live.screen_copy(b"%!PS-Adobe-3.0 EPSF-3.0\n", (640, 360)) is None


def test_a_copy_is_turned_the_way_the_camera_says():
    photo = Image.new("RGB", (2400, 1600))
    exif = photo.getexif()
    exif[0x0112] = 6                      # turn a quarter clockwise
    data = io.BytesIO()
    photo.save(data, "JPEG", exif=exif)

    body, mime = live.screen_copy(data.getvalue(), (640, 360))
    copy = Image.open(io.BytesIO(body))
    assert mime == "image/jpeg"
    assert copy.size == (640, 960)        # upright, still covering the box


def test_a_copy_keeps_its_transparency():
    data = io.BytesIO()
    Image.new("RGBA", (2400, 1600), (255, 0, 0, 0)).save(data, "PNG")

    body, mime = live.screen_copy(data.getvalue(), (640, 360))
    assert mime == "image/png"
    assert Image.open(io.BytesIO(body)).getpixel((0, 0))[3] == 0
