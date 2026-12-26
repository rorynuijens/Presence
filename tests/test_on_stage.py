"""
test_on_stage.py — The talk's two windows, during the talk.

*  The presenter does nothing between two seconds.
*  An audience view closed by accident comes back from the screen button.
*  Only the page on screen and the next one are kept.
*  A picture of a slide has the slide's own shape.
*  Reset starts a rehearsal's measurements again.
"""

import io
import time
from types import SimpleNamespace

import pytest

pytest.importorskip("gi")
PIL = pytest.importorskip("PIL.Image")

from presence.slides.thumbnails_render import (THUMB_H, THUMB_W, PdfPages,  # noqa: E402
                                               png_ratio, render_thumbnails)
from tests.test_presenter import (_png, _slides, presenter,  # noqa: E402, F401
                                  slideshow)
from tests.test_talk_clock import FakeTime  # noqa: E402


def _pdf(tmp_path, pages=6, size="1024px 768px"):
    weasyprint = pytest.importorskip("weasyprint")
    path = tmp_path / "talk.pdf"
    weasyprint.HTML(string=(
        f"<style>@page {{ size: {size}; margin: 0; background: navy }}"
        "p { break-after: page }</style>" + "<p>x</p>" * (pages - 1) + "x"
    )).write_pdf(path)
    return path


def _until(true, seconds=5):
    from gi.repository import GLib
    end = time.monotonic() + seconds
    while not true() and time.monotonic() < end:
        GLib.MainContext.default().iteration(False)
        time.sleep(0.002)
    assert true()


# ── Pictures have the slide's shape ──────────────────────────────────────────

@pytest.mark.parametrize("size, shape", [
    ("1280px 720px", (THUMB_W, THUMB_H)),
    ("1024px 768px", (720, 540)),
    ("1280px 800px", (864, 540)),
])
def test_a_thumbnail_has_no_band_beside_the_slide(tmp_path, size, shape):
    pngs = render_thumbnails(_pdf(tmp_path, 2, size).read_bytes(), 2)
    picture = PIL.open(io.BytesIO(pngs[0])).convert("RGB")
    assert picture.size == shape
    assert picture.getpixel((shape[0] - 2, shape[1] // 2)) == (0, 0, 128)
    assert png_ratio(pngs[0]) == pytest.approx(shape[0] / shape[1])


@pytest.mark.parametrize("data", [None, b"", b"not a png", _png()[:20]])
def test_the_shape_of_nothing_is_not_known(data):
    assert png_ratio(data) is None


def test_the_strip_takes_the_shape_of_the_deck(gtk):
    from presence.model import parse_deck
    from presence.sidebar import Sidebar, thumbnail_height
    buf = io.BytesIO()
    PIL.new("RGB", (720, 540)).save(buf, "PNG")
    deck = parse_deck("# A\n\n---\n\n# B")
    bar = Sidebar()
    bar.update_from_conversion([{}, {}], [None, buf.getvalue()], deck)

    def heights():
        return {tuple(row._picture.get_size_request()) for row in bar._rows}
    assert heights() == {(320, 240)}
    bar.set_thumbnail_size(400)
    assert heights() == {(400, 300)}
    bar.update_from_deck(parse_deck("# A\n\n---\n\n# B\n\n---\n\n# C"))
    assert heights() == {(400, 300)}            # a new slide too
    assert thumbnail_height(320) == 180


# ── The pages kept ───────────────────────────────────────────────────────────

def test_only_the_page_on_screen_and_the_next_are_kept(slideshow, tmp_path):  # noqa: F811
    win = slideshow(n_slides=6, pdf_path=_pdf(tmp_path))
    win.load()
    _until(lambda: 1 in win._pages)
    for stop in (1, 2, 3):
        win.show_step(stop)
        _until(lambda stop=stop: set(win._pages) == {stop, stop + 1})
    win.show_step(5)                            # a jump draws its own page
    assert win._pages[5] is win._picture.get_paintable()
    _until(lambda: not win._drawing)
    assert set(win._pages) == {5}


def test_a_page_drawn_for_where_the_talk_was_is_let_go(slideshow):  # noqa: F811
    win = slideshow(n_slides=9)
    win._pending = 7
    win._drawing = True
    win._store_page(3, object())
    assert win._pages == {} and not win._drawing


def test_a_closed_talk_holds_no_page(slideshow):  # noqa: F811
    from tests.test_presenter import _page
    win = slideshow(n_slides=2)
    win._pages[0] = _page()
    win.show_step(0)
    picture = win._picture
    win.close_by_presenter()
    assert picture.get_paintable() is None and win._pages == {}


def test_the_room_sees_the_colours_of_the_page(gtk, tmp_path):
    from presence.presenter.slideshow_window import _texture
    page = PdfPages.from_path(_pdf(tmp_path, 1)).render(0, 400, _texture)
    picture = PIL.open(io.BytesIO(page.save_to_png_bytes().get_data()))
    assert picture.size == (400, 300)
    assert picture.convert("RGB").getpixel((200, 200)) == (0, 0, 128)


# ── The audience view comes back ─────────────────────────────────────────────

def test_the_screen_button_brings_a_closed_audience_view_back(slideshow, monkeypatch):  # noqa: F811
    win = slideshow(n_slides=2)
    told, done = [], []
    win._presenter = SimpleNamespace(audience_hidden=told.append)
    monkeypatch.setattr(win, "present", lambda: done.append("present"))
    monkeypatch.setattr(win.placement, "move_to_other_monitor",
                        lambda: done.append("move"))
    win.do_close_request()
    assert told == [True]
    win.move_to_other_monitor()
    assert told == [True, False] and done == ["present"]
    win.move_to_other_monitor()                 # on screen again: it moves
    assert done == ["present", "move"]


def test_the_presenter_says_that_the_audience_view_is_closed(presenter):  # noqa: F811
    win = presenter()
    before = win._swap_btn.get_tooltip_text()
    win.audience_hidden(True)
    assert win._swap_btn.get_tooltip_text() == "Show slideshow again"
    assert win._monitor_icon.get_tooltip_text() == "The slideshow is closed"
    win.audience_hidden(False)
    assert win._swap_btn.get_tooltip_text() == before
    assert "closed" not in win._monitor_icon.get_tooltip_text()


# ── At rest ──────────────────────────────────────────────────────────────────

def _clock(win):
    now = FakeTime()
    win._timer._clock._now = now
    win._timer._clock.start()
    return now


def test_nothing_is_redrawn_between_two_seconds(presenter):  # noqa: F811
    win = presenter()
    now, shown = _clock(win), []
    win._timer.connect("shown", lambda *_args: shown.append(now.now))
    for _tick in range(40):                     # ten seconds
        now.now += 0.25
        win._timer._tick()
    assert len(shown) <= 11


def test_the_divider_follows_the_width_without_a_frame_callback(presenter):  # noqa: F811
    win = presenter()
    places = []
    win._body = SimpleNamespace(get_width=lambda: 1000,
                                set_position=places.append)
    win._on_body_resized()
    first = win._share_source
    win._on_body_resized()                      # once per layout, not per step
    assert first is not None and win._share_source == first
    _until(lambda: win._share_source is None)
    win._keep_body_share()                      # the same width: left alone
    assert places == [420]


# ── Reset ────────────────────────────────────────────────────────────────────

def test_reset_forgets_what_the_rehearsal_measured(presenter):  # noqa: F811
    win = presenter(_slides(3))
    timer, now = win._timer, _clock(win)
    now.now += 60
    timer.move_to(1)
    now.now += 20
    timer.move_to(0)
    timer.reset()
    now.now += 30
    assert timer.rehearsal_times() == [30.0, None, None]


# ── In Dutch ─────────────────────────────────────────────────────────────────

def test_the_scanner_sees_a_sentence_made_before_it_is_shown(tmp_path):
    from tests import i18n_scan as scan
    bad = tmp_path / "bad.py"
    bad.write_text(
        "def show(self, t):\n"
        "    said = f'{t} ahead'\n"
        "    if t > 9:\n"
        "        said += f' · {t} rehearsed'\n"
        "    self.label.set_text(said)\n"
        "    self.disk.show_banner(f'“{t}” was changed', 'Reload')\n"
        "def pace(self) -> str:\n"
        "    return 'as rehearsed'\n"
        "def style(self) -> str:\n"
        "    return 'box { color: red; }'\n")
    assert sorted(u.text.strip() for u in scan.unmarked_in(bad)) == sorted([
        "ahead", "· {…} rehearsed", "“{…}” was changed", "Reload",
        "as rehearsed"])
