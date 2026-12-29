"""
test_on_stage.py — The talk's two windows, during the talk.

*  The presenter does nothing between two seconds.
*  An audience view closed by accident comes back from the screen button.
*  Only the page on screen and the next one are kept.
*  A picture of a slide has the slide's own shape.
*  Reset starts a rehearsal's measurements again.
*  The presenter always knows whether the room's screen is blank, and says so.
*  Pictures of reveal steps are ready before the key that shows them.
*  Quitting ends the talk, so that a rehearsal keeps its times.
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
    _until(lambda: 1 in win._pages.kept)
    for stop in (1, 2, 3):
        win.show_step(stop)
        _until(lambda stop=stop: set(win._pages.kept) == {stop, stop + 1})
    win.show_step(5)                            # a jump draws its own page
    assert win._pages.kept[5] is win._picture.get_paintable()
    _until(lambda: not win._pages.drawing)
    assert set(win._pages.kept) == {5}


def test_a_page_drawn_for_where_the_talk_was_is_let_go(slideshow):  # noqa: F811
    win = slideshow(n_slides=9)
    win._pages.move_to(7)
    win._pages.drawing = True
    win._pages.store(3, object())
    assert win._pages.kept == {} and not win._pages.drawing


def test_a_closed_talk_holds_no_page(slideshow):  # noqa: F811
    from tests.test_presenter import _page
    win = slideshow(n_slides=2)
    win._pages.kept[0] = _page()
    win.show_step(0)
    picture = win._picture
    win.close_by_presenter()
    assert picture.get_paintable() is None and win._pages.kept == {}


def test_the_room_sees_the_colours_of_the_page(gtk, tmp_path):
    from presence.presenter.drawn_pages import texture_of
    page = PdfPages.from_path(_pdf(tmp_path, 1)).render(0, 400, texture_of)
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
    assert not win._closed_banner.get_revealed()
    win.audience_hidden(True)
    assert win._closed_banner.get_revealed()
    win._closed_banner.emit("button-clicked")
    assert win._slideshow.moved == 1
    win.audience_hidden(False)
    assert not win._closed_banner.get_revealed()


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


# ── A blank screen (#80, I49) ────────────────────────────────────────────────

def _key(win, name):
    from gi.repository import Gdk
    return win._on_key(None, getattr(Gdk, f"KEY_{name}"), 0, 0)


def _says_blank(win) -> bool:
    said = {win._blank_btn.get_active(), win._blank_label.get_visible(),
            win._current_picture.has_css_class("unseen"), bool(win._blank_color)}
    assert len(said) == 1                       # they never disagree
    return said.pop()


def test_the_next_button_lifts_a_blank_as_the_key_does(presenter):  # noqa: F811
    win = presenter()
    _key(win, "b")
    assert _says_blank(win)
    win._next_btn.emit("clicked")
    assert not _says_blank(win) and win._current == 0
    assert win._slideshow.blanks == ["#000000", None]
    _key(win, "Right")                          # not swallowed any more
    assert win._current == 1


def test_picking_a_slide_while_blank_forgets_the_blank(presenter):  # noqa: F811
    win = presenter()
    _key(win, "w")
    assert win._blank_label.get_label() == "The screen is white"
    win._open_overview()
    win._pick_from_overview(2)
    assert not _says_blank(win) and win._current == 2
    _key(win, "Left")
    assert win._current == 1


def test_the_blank_button_stays_in_and_lifts_either_colour(presenter):  # noqa: F811
    win = presenter()
    win._blank_btn.emit("clicked")
    assert _says_blank(win) and win._slideshow.blanks[-1] == "#000000"
    assert win._blank_label.get_label() == "The screen is black"
    _key(win, "w")                              # from black to white
    assert _says_blank(win) and win._slideshow.blanks[-1] == "#ffffff"
    win._blank_btn.emit("clicked")
    assert not _says_blank(win) and win._slideshow.blanks[-1] is None


# ── The header (I50) ─────────────────────────────────────────────────────────

def test_the_menu_does_what_its_buttons_did(presenter):  # noqa: F811
    win = presenter()
    _clock(win).now += 30
    win.activate_action("talk.reset", None)
    assert win._timer.elapsed == 0
    win.activate_action("talk.swap", None)
    assert win._slideshow.moved == 1


def test_the_open_menu_keeps_its_keys(presenter):  # noqa: F811
    win = presenter()
    win._menu_btn = SimpleNamespace(get_active=lambda: True)
    assert _key(win, "Down") is False and _key(win, "Escape") is False
    assert win._current == 0


def test_two_screens_need_no_warning(presenter):  # noqa: F811
    win = presenter()
    real = win._monitors
    for screens, warns in ((1, True), (2, False)):
        win._monitors = SimpleNamespace(get_n_items=lambda n=screens: n)
        win._update_monitor_indicator()
        assert win._monitor_icon.get_visible() is warns
    win._monitors = real


# ── Steps drawn ahead (I51) ──────────────────────────────────────────────────

def test_a_step_is_drawn_before_its_key_and_let_go_after(gtk, tmp_path):
    from presence.presenter.drawn_pages import DrawnPages
    pages = DrawnPages([None, 1, 2, 3, 4, None], 200, around=(0, 1, 2, -1))
    pages.pdf = PdfPages.from_path(_pdf(tmp_path))
    pages.move_to(1)
    _until(lambda: set(pages.kept) == {1, 2, 3})    # stop 0 has a thumbnail
    drawn = []
    pages.pdf = SimpleNamespace(render=lambda page, *_a: drawn.append(page))
    pages.move_to(2)
    assert pages.picture(2) is not None and pages.picture(3) is not None
    _until(lambda: not pages.drawing)
    assert drawn == [4] and set(pages.kept) == {1, 2, 3, 4}
    pages.move_to(5)
    assert set(pages.kept) == {4}
    pages.close()
    pages.store(4, object())
    assert pages.kept == {}


# ── Quitting during a rehearsal (#82) ────────────────────────────────────────

def test_quitting_ends_the_talk_by_closing_it(app_factory, monkeypatch):
    # GTK does not close a window that was never shown, so a stand-in.
    app, ended = app_factory(), []
    talk = SimpleNamespace(close=lambda: ended.append("closed"),
                           destroy=lambda: None)
    monkeypatch.setattr(app, "get_windows", lambda: [talk])
    monkeypatch.setattr(app, "quit", lambda: ended.append("quit"))
    app.quit_when_saved()
    assert ended == ["closed", "quit"]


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
