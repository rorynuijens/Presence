"""
test_in_the_room.py — Showing the room where to look, and what went wrong there.

*  A drag asks for exactly the part it went over, in any shape.
*  The room sees the dot and the part; the presenter shows the same.
*  Escape shows the whole slide before it ends the talk.
*  Pages are drawn for the screen the window is on (#102).
*  Every key a clicker or a number pad sends does something (#103).
*  A talk closes, whatever becomes of its rehearsal's times (#104).
"""

from types import SimpleNamespace

import pytest

pytest.importorskip("gi")

from gi.repository import Gdk  # noqa: E402

from presence.presenter.pointing import WHOLE, Part, part_between  # noqa: E402
from presence.slides.thumbnails_render import PdfPages  # noqa: E402
from tests.test_on_stage import _pdf  # noqa: E402
from tests.test_presenter import (FakeSlideshow, _page, _slides,  # noqa: E402, F401
                                  presenter, slideshow)


class Room(FakeSlideshow):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.points, self.parts = [], []

    def point(self, place):      self.points.append(place)
    def show_part(self, part):   self.parts.append(part)


@pytest.fixture
def talk(presenter, monkeypatch):  # noqa: F811
    """A presenter whose picture of the slide is 160 by 90 pixels."""
    monkeypatch.setattr("presence.presenter.presenter_window.SlideshowWindow", Room)
    win = presenter()
    monkeypatch.setattr(type(win._marks), "_slide", lambda _self: (0, 0, 160, 90))
    win._go_to_stop(0)
    return win


def _drag(win, start, by):
    pointing = win._pointing
    pointing._on_drag_begin(None, *start)
    pointing._on_drag_update(None, *by)
    pointing._on_drag_end()


# ── The part ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("start, end, part", [
    ((.2, .2), (.6, .3), (.2, .2, .4, .1)),         # a line
    ((.6, .9), (.5, .1), (.5, .1, .1, .8)),         # a column, from below
    ((.5, .5), (.7, .5), (.5, .5, .2, .05)),        # never thinner than this
    ((.98, .99), (1, 1), (.95, .95, .05, .05)),     # and still on the slide
    ((0, 0), (1, 1), (0, 0, 1, 1)),
])
def test_a_drag_asks_for_what_it_went_over(start, end, part):
    assert part_between(start, end) == pytest.approx(part)


def test_a_click_asks_for_nothing():
    assert part_between((.5, .5), (.51, .505)) is None


def test_a_place_on_the_slide_is_another_place_in_the_part():
    assert Part(.5, .5, .5, .25).place_in((.75, .625)) == (.5, .5)
    assert Part(.5, .5, .5, .25).place_in((.75, .8)) is None
    assert WHOLE.place_in((.4, .6)) == (.4, .6)


def test_a_part_is_drawn_sharp_and_in_its_own_shape(tmp_path):
    weasyprint = pytest.importorskip("weasyprint")
    path = tmp_path / "quarters.pdf"
    weasyprint.HTML(string=(
        "<style>@page { size: 800px 400px; margin: 0; background: white }"
        "div { position: absolute; left: 400px; top: 200px; width: 400px;"
        " height: 200px; background: #0000ff }</style><div></div>"
    )).write_pdf(path)

    def corners(surface):
        surface.flush()
        data, row = surface.get_data(), surface.get_stride()
        w, h = surface.get_width(), surface.get_height()
        return (w, h), [bytes(data[y * row + x * 4:y * row + x * 4 + 3])
                        for x, y in ((3, 3), (w - 4, h - 4))]
    pdf = PdfPages.from_path(path)
    blue, white = b"\xff\x00\x00", b"\xff\xff\xff"
    assert pdf.render(0, 600, corners) == ((600, 300), [white, blue])
    assert pdf.render(0, 600, corners, (.5, .5, .5, .5)) == ((600, 300), [blue, blue])
    # A wide part takes the whole width, and a tall one the whole height.
    assert pdf.render(0, 600, corners, (.5, .5, .5, .1)) == ((600, 60), [blue, blue])
    assert pdf.render(0, 600, corners, (.5, .5, .1, .5)) == ((120, 300), [blue, blue])


# ── The pointer ──────────────────────────────────────────────────────────────

def test_the_dot_shows_while_the_key_is_held(talk):
    talk._pointing._on_mouse(None, 40, 45)
    assert talk._slideshow.points == []
    assert talk.handle_key(Gdk.KEY_l) is True
    assert talk._slideshow.points == [(.25, .5)] and talk._marks.dot == (.25, .5)
    talk._pointing._on_mouse(None, 80, 45)
    talk._pointing._on_key_up(None, Gdk.KEY_L, 0, 0)
    assert talk._slideshow.points[1:] == [(.5, .5), None]
    assert talk._marks.dot is None


def test_the_button_does_the_same_until_it_is_pressed_again(talk):
    talk._pointer_btn.set_active(True)
    talk._pointing._on_mouse(None, 40, 45)
    talk._pointing._on_leave()
    assert talk._slideshow.points == [(.25, .5), None]


def test_a_window_that_loses_the_keyboard_lets_go_of_the_pointer(talk):
    talk._pointing._on_mouse(None, 40, 45)
    talk.handle_key(Gdk.KEY_l)
    talk._pointing._on_active(talk, None)       # never presented: not active
    assert talk._slideshow.points[-1] is None


def test_there_is_no_dot_on_a_blank_screen(talk):
    talk._pointer_btn.set_active(True)
    talk._pointing._on_mouse(None, 40, 45)
    talk.handle_key(Gdk.KEY_b)
    assert talk._slideshow.points[-1] is None and talk._marks.dot is None
    talk.handle_key(Gdk.KEY_b)
    assert talk._slideshow.points[-1] == (.25, .5)


# ── The zoom ─────────────────────────────────────────────────────────────────

def test_the_presenter_frames_what_the_room_sees(talk):
    _drag(talk, (0, 0), (80, 45))
    assert talk._slideshow.parts == [(0, 0, .5, .5)]
    assert talk._marks.frame == (0, 0, .5, .5) and talk._whole_btn.get_visible()
    talk._pointer_btn.set_active(True)
    talk._pointing._on_mouse(None, 40, 22.5)
    assert talk._slideshow.points == [(.5, .5)]
    talk._pointing._on_mouse(None, 120, 22.5)
    assert talk._slideshow.points[-1] is None and talk._marks.dot is None


def test_escape_shows_the_whole_slide_and_then_ends_the_talk(talk, monkeypatch):
    closed = []
    monkeypatch.setattr(type(talk), "close", lambda _self: closed.append(True))
    _drag(talk, (0, 0), (80, 45))
    talk.handle_key(Gdk.KEY_b)
    talk.handle_key(Gdk.KEY_Escape)             # the slide comes back, zoomed
    assert talk._pointing.part is not None and not talk._blank_color
    talk.handle_key(Gdk.KEY_Escape)
    assert talk._slideshow.parts[-1] is None and not talk._whole_btn.get_visible()
    talk._pointing._on_drag_begin(None, 0, 0)
    talk.handle_key(Gdk.KEY_Escape)             # halfway a drag
    assert closed == []
    talk.handle_key(Gdk.KEY_Escape)
    assert closed == [True]


def test_another_slide_is_shown_whole(talk):
    _drag(talk, (0, 0), (80, 45))
    talk.handle_key(Gdk.KEY_Right)
    assert talk._pointing.part is None and talk._marks.frame is None


def test_a_blank_screen_stays_blank_when_a_part_is_picked(slideshow, tmp_path):  # noqa: F811
    win = slideshow(3, pdf_path=_pdf(tmp_path, 3))
    win.load()
    win.set_blank("#000000")
    win.show_part(Part(0, 0, .5, .5))
    assert win._picture.get_paintable() is None
    whole = win._pages.picture(0)
    win.set_blank(None)
    assert win._picture.get_paintable() not in (None, whole)
    win.show_step(0)
    assert win._picture.get_paintable() is whole


# ── #102: the screen the window is on ────────────────────────────────────────

def test_pages_are_drawn_again_for_another_screen(slideshow, tmp_path,  # noqa: F811
                                                  monkeypatch):
    win = slideshow(3, pdf_path=_pdf(tmp_path, 3))
    monkeypatch.setattr(win, "_slideshow_width", lambda: 1280)
    win.load()
    assert win._picture.get_paintable().get_width() == 1280
    monkeypatch.setattr(win, "_slideshow_width", lambda: 3840)
    win._fit_screen()
    assert win._picture.get_paintable().get_width() == 3840
    win._pages.store(1, _page(), 1280)          # begun for the old screen
    assert 1 not in win._pages.kept


def test_a_blank_screen_stays_blank_on_another_screen(slideshow, tmp_path,  # noqa: F811
                                                      monkeypatch):
    win = slideshow(3, pdf_path=_pdf(tmp_path, 3))
    win.load()
    win.set_blank("#ffffff")
    monkeypatch.setattr(win, "_slideshow_width", lambda: 3000)
    win._fit_screen()
    assert win._pages.width == 3000 and win._picture.get_paintable() is None


# ── #103: the keys ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("key, stop", [
    ("Home", 0), ("End", 4), ("KP_Home", 0), ("KP_End", 4),
    ("KP_Right", 3), ("KP_Down", 3), ("KP_Page_Down", 3),
    ("KP_Left", 1), ("KP_Up", 1), ("KP_Page_Up", 1),
])
def test_every_key_that_goes_somewhere_goes_there(presenter, key, stop):  # noqa: F811
    win = presenter(_slides(5))
    win._go_to_stop(2)
    assert win.handle_key(getattr(Gdk, f"KEY_{key}")) is True
    assert win._slideshow.shown[-1] == stop


def test_end_goes_to_the_last_slide_that_is_not_skipped(presenter):  # noqa: F811
    slides = _slides(4, pages=[0, 1, 2, 3])
    slides[3]["skipped"] = True
    win = presenter(slides)
    win.handle_key(Gdk.KEY_End)
    assert win._current == 2


@pytest.mark.parametrize("key", ["period", "KP_Decimal"])
def test_a_clickers_black_screen_button_works(presenter, key):  # noqa: F811
    win = presenter()
    win.handle_key(getattr(Gdk, f"KEY_{key}"))
    assert win._slideshow.blanks == ["#000000"]


# ── #104: a full disk ────────────────────────────────────────────────────────

def test_a_talk_is_closed_before_its_times_are_saved(presenter, monkeypatch):  # noqa: F811
    win = presenter()
    seen = []

    def full_disk(_measured):
        seen.append((win._slideshow.closed, win._style._provider))
        raise OSError(28, "No space left on device")
    win._rehearsing, win._on_rehearsed = True, full_disk
    monkeypatch.setattr(win._timer, "rehearsal_times", lambda: [3.0])
    with pytest.raises(OSError):
        win.do_close_request()
    assert seen == [(1, None)]


def test_times_that_cannot_be_saved_are_told():
    from presence.talk_controller import TalkController
    errors = []
    talks = TalkController(SimpleNamespace(show_error=errors.append))

    def full_disk(*_args):
        raise OSError(28, "No space left on device")
    talks._rehearsals.record = full_disk
    talks.keep_rehearsal(None, "# One", [3.0])
    assert len(errors) == 1 and "No space left on device" in errors[0]
