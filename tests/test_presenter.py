"""
test_presenter.py — the presenter view and the audience screen, as widgets.

These are the first tests in the suite that build real GTK widgets.  They can
be, now that conftest.py no longer pins the backend GTK 4 dropped; see the
``gtk`` fixture there for what that costs (a display) and how to supply one.

Nothing here presents a window.  ``SlideshowWindow`` is driven directly —
constructing a toplevel neither maps nor shows it — while ``PresenterWindow``
is built with a stand-in slideshow, because its ``__init__`` presents the
audience window and fullscreens it, which a test run must not do to the
desktop it is running on.

What is worth pinning here is the part of a talk that cannot be retried: the
audience screen showing the right page, the blank staying blank until it is
taken down, and every guard on the closing path holding once the window is
gone.
"""
import io

import pytest

pytest.importorskip("gi")
PIL = pytest.importorskip("PIL.Image")

from presence.slides.script import deck_schedule  # noqa: E402
from presence.presenter import PresenterWindow, SlideshowWindow, stops_from  # noqa: E402
from presence.prefs import PresentationPrefs  # noqa: E402


# ── Helpers ───────────────────────────────────────────────────────────────────

def _png(colour=(200, 40, 40)) -> bytes:
    """A tiny valid PNG, so a Gtk.Picture has something real to hold."""
    buf = io.BytesIO()
    PIL.new("RGB", (8, 6), colour).save(buf, format="PNG")
    return buf.getvalue()


def _page():
    """A drawn page, as the audience window keeps one."""
    from presence.app_utils import png_bytes_to_texture
    return png_bytes_to_texture(_png())


def _slides(n=3, *, notes=True, pages=None) -> list[dict]:
    """slide_info shaped the way converter.convert() hands it over."""
    out = []
    for i in range(n):
        info = {
            "title": f"Slide {i + 1} title",
            "notes": f"What to say over slide {i + 1}." if notes else "",
            "body":  f"# Slide {i + 1} title\n\nSome words.",
        }
        if pages is not None:
            info["page_index"] = pages[i]
        out.append(info)
    return out


class FakeSlideshow:
    """
    Stands in for SlideshowWindow while the presenter is under test.

    The real one presents itself and fullscreens on a monitor; what the
    presenter needs from it is four verbs, and this records them.
    """

    def __init__(self, **kwargs):
        self.kwargs      = kwargs
        self.shown       = []
        self.blanks      = []
        self.presented   = 0
        self.loaded      = 0
        self.moved       = 0
        self.closed      = 0

    def present(self):            self.presented += 1
    def load(self):               self.loaded += 1
    def show_step(self, index):   self.shown.append(index)
    def set_blank(self, colour):  self.blanks.append(colour)
    def move_to_other_monitor(self): self.moved += 1
    def close_by_presenter(self): self.closed += 1


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def slideshow(gtk):
    """A real SlideshowWindow, torn down through its own closing path."""
    made = []

    def build(n_slides=3, slide_pages=None, pdf_path=None):
        win = SlideshowWindow(pdf_path=pdf_path, n_steps=n_slides,
                              presenter_window=None, parent_window=None,
                              step_pages=slide_pages)
        made.append(win)
        return win

    yield build
    for win in made:
        win.close_by_presenter()


@pytest.fixture
def presenter(gtk, monkeypatch):
    """A real PresenterWindow whose audience window is a stand-in."""
    monkeypatch.setattr("presence.presenter.presenter_window.SlideshowWindow", FakeSlideshow)
    made = []

    def build(slide_info=None, thumbnails=None, **prefs):
        parent = gtk.Window()
        win = PresenterWindow(
            html_uri="file:///nonexistent.html",
            slide_info=slide_info if slide_info is not None else _slides(),
            thumbnails=thumbnails if thumbnails is not None else [],
            parent_window=parent,
            prefs=PresentationPrefs(**prefs),
        )
        made.append((win, parent))
        return win

    yield build
    for win, parent in made:
        win.do_close_request()
        win.destroy()
        parent.destroy()


# ── The page a slide lives on ─────────────────────────────────────────────────
#
# A slide that overflows leaves a continuation page behind it, so the n-th
# page stops being the n-th slide.  Everything made out of the PDF has to
# index by page_index; the slideshow is the copy of that rule the audience
# sees, so it is the one worth pinning.

def test_slide_pages_read_off_the_build():
    stops, pages = stops_from(_slides(3, pages=[0, 1, 3]))
    assert stops == [(0, 0), (1, 0), (2, 0)]
    assert pages == [0, 1, 3]


def test_slide_pages_fall_back_when_the_build_did_not_say():
    # A build made before slides carried a page index: fall back rather than
    # index by a half-filled list.
    info = _slides(3, pages=[0, 1, 3])
    del info[1]["page_index"]
    assert stops_from(info) == ([(0, 0), (1, 0), (2, 0)], [0, 1, 2])
    assert stops_from([]) == ([], [])


def test_slideshow_asks_for_the_page_the_slide_starts_on(slideshow):
    win = slideshow(n_slides=3, slide_pages=[0, 1, 3])
    assert [win._pages.page_of(i) for i in range(3)] == [0, 1, 3]


def test_slideshow_falls_back_to_one_page_per_slide(slideshow):
    win = slideshow(n_slides=3, slide_pages=None)
    assert [win._pages.page_of(i) for i in range(3)] == [0, 1, 2]
    # Off the end, rather than IndexError into a live presentation.
    assert win._pages.page_of(9) is None
    assert win._pages.picture(9) is None


# ── Navigating the audience screen ────────────────────────────────────────────

def test_show_slide_clamps_to_the_deck(slideshow):
    win = slideshow(n_slides=3)
    win.show_step(-5)
    assert win._pending == 0
    win.show_step(99)
    assert win._pending == 2


def test_show_slide_puts_the_page_on_screen(slideshow):
    win = slideshow(n_slides=2)
    win._pages.kept[1] = _page()
    win.show_step(1)
    assert win._picture.get_paintable() is not None


# ── Blanking ──────────────────────────────────────────────────────────────────

def test_blanking_takes_the_slide_down(slideshow):
    win = slideshow(n_slides=2)
    win._pages.kept[0] = _page()
    win.show_step(0)
    win.set_blank("#000000")
    assert win._blanked is True
    assert win._picture.get_paintable() is None


def test_unblanking_puts_the_same_slide_back(slideshow):
    win = slideshow(n_slides=2)
    win._pages.kept[1] = _page()
    win.show_step(1)
    win.set_blank("#ffffff")
    win.set_blank(None)
    assert win._blanked is False
    assert win._pending == 1
    assert win._picture.get_paintable() is not None


def test_the_prefetch_landing_does_not_lift_a_blank(slideshow):
    # A page finishes drawing while the speaker is talking to a blank
    # screen.  Keeping it must not put a slide back in front of the
    # room; only the speaker takes the blank down.
    win = slideshow(n_slides=2)
    win.set_blank("#000000")
    win._pages.store(1, _page())
    assert win._pages.kept[1] is not None      # kept
    assert win._picture.get_paintable() is None   # but still blank


def test_moving_on_lifts_the_blank(slideshow):
    win = slideshow(n_slides=2)
    win.set_blank("#000000")
    win._pages.kept[1] = _page()
    win.show_step(1)
    assert win._blanked is False
    assert win._picture.get_paintable() is not None


# ── The closing path ──────────────────────────────────────────────────────────

def test_closing_drops_the_deck_and_disarms_every_guard(slideshow):
    win = slideshow(n_slides=3)
    win._pages.kept[0] = _page()
    win.close_by_presenter()

    assert win._closing is True
    assert win._pages.kept == {}
    assert win._pdf is None
    assert win.placement._monitors_handler is None
    # Every entry point a pending callback could still reach must be inert
    # rather than raising into the main loop.
    win.show_step(1)
    win.set_blank("#000000")
    win.set_blank(None)
    win._pages.store(1, _page())
    win.load()
    win.move_to_other_monitor()


def test_the_user_closing_the_slideshow_only_hides_it(slideshow):
    # Closing from the taskbar must not destroy the window the presenter is
    # still driving; it hides, and the presenter can put it back.
    win = slideshow(n_slides=2)
    assert win.do_close_request() is True
    win._closing = True
    assert win.do_close_request() is False


# ── The presenter view ────────────────────────────────────────────────────────

def test_presenter_opens_the_audience_window(presenter):
    win = presenter()
    assert isinstance(win._slideshow, FakeSlideshow)
    assert win._slideshow.presented == 1
    assert win._slideshow.loaded == 1


def test_presenter_hands_the_page_map_to_the_slideshow(presenter):
    win = presenter(slide_info=_slides(3, pages=[0, 1, 3]))
    assert win._slideshow.kwargs["step_pages"] == [0, 1, 3]


def test_going_to_a_slide_moves_both_screens(presenter):
    win = presenter()
    win._go_to(1)
    assert win._current == 1
    assert win._slideshow.shown[-1] == 1
    assert win._counter_label.get_text() == "2 / 3"
    assert win._slide_title_label.get_label() == "Slide 2 title"


def test_navigation_clamps_at_both_ends(presenter):
    win = presenter()
    win._go_to(0)
    win._prev()
    assert win._current == 0
    win._go_to(2)
    win._next()
    assert win._current == 2
    assert win._counter_label.get_text() == "3 / 3"


def test_thumbnails_follow_the_cursor_and_clear_past_the_end(presenter):
    win = presenter(thumbnails=[_png(), _png(), _png()])
    win._go_to(0)
    assert win._current_picture.get_paintable() is not None
    assert win._next_picture.get_paintable() is not None
    win._go_to(2)                       # last slide: nothing comes next
    assert win._current_picture.get_paintable() is not None
    assert win._next_picture.get_paintable() is None


def test_a_deck_with_no_thumbnails_yet_still_navigates(presenter):
    win = presenter(thumbnails=[])
    win._go_to(1)
    assert win._current_picture.get_paintable() is None


# ── Blanking, from the speaker's keyboard ─────────────────────────────────────

def test_b_and_w_blank_to_their_colours(presenter):
    win = presenter()
    win._toggle_blank("black")
    assert win._slideshow.blanks[-1] == "#000000"
    win._toggle_blank("black")
    assert win._slideshow.blanks[-1] is None
    win._toggle_blank("white")
    assert win._slideshow.blanks[-1] == "#ffffff"


def test_a_navigation_key_lifts_the_blank_instead_of_advancing(presenter):
    from gi.repository import Gdk
    win = presenter()
    win._go_to(0)
    win._on_key(None, Gdk.KEY_b, 0, 0)
    assert win._blank_color == "black"

    handled = win._on_key(None, Gdk.KEY_Right, 0, 0)
    assert handled is True
    assert win._blank_color == ""
    assert win._current == 0            # the slide did not move

    win._on_key(None, Gdk.KEY_Right, 0, 0)
    assert win._current == 1


def test_arrows_and_space_step_the_deck(presenter):
    from gi.repository import Gdk
    win = presenter()
    win._go_to(0)
    for key in (Gdk.KEY_Right, Gdk.KEY_Page_Down, Gdk.KEY_space):
        before = win._current
        win._on_key(None, key, 0, 0)
        assert win._current == min(before + 1, 2)
    win._on_key(None, Gdk.KEY_Left, 0, 0)
    assert win._current == 1


# ── Pace ──────────────────────────────────────────────────────────────────────

def test_pace_reads_the_window_a_slide_is_due_in(presenter):
    win = presenter()
    win._timer._schedule = [60, 120, 180]

    win._timer.slide, win._timer.elapsed = 1, 30      # due from 60s: still early
    win._timer._update_pace()
    assert win._timer._pace_label.get_text() == "0:30 ahead"
    assert "ahead" in win._timer._pace_label.get_css_classes()

    win._timer.elapsed = 90                       # inside 60–120
    win._timer._update_pace()
    assert win._timer._pace_label.get_text() == "on pace"

    win._timer.elapsed = 150                      # past 120
    win._timer._update_pace()
    assert win._timer._pace_label.get_text() == "0:30 behind"
    assert "behind" in win._timer._pace_label.get_css_classes()


def test_pace_says_nothing_when_there_is_nothing_to_measure(presenter):
    win = presenter()
    win._timer._schedule = []
    win._timer._update_pace()
    assert win._timer._pace_label.get_text() == ""
    win._timer._schedule = [0, 0]
    win._timer._update_pace()
    assert win._timer._pace_label.get_text() == ""


def test_a_slide_says_whether_its_time_is_scripted_or_guessed(presenter):
    win = presenter(slide_info=[
        {"title": "One", "notes": "Say this over the first slide.", "body": ""},
        {"title": "Two", "notes": "",                               "body": "words"},
    ])
    win._timer._schedule = [30, 75]

    win._timer.slide = 0
    assert win._timer.slide_time() == "0:30 of script"

    win._timer.slide = 1
    assert win._timer.slide_time() == "0:45 estimated"


# ── The clock ─────────────────────────────────────────────────────────────────
#
# The clock is read, not counted (talk_clock.py): setting _elapsed puts it at
# that second and a tick shows it.  These used to set one second fewer and
# rely on the tick adding one, which is the drift #10 fixed.

def test_counting_up_has_nothing_to_warn_about(presenter):
    win = presenter()
    win._timer.target_secs = 0

    win._timer.elapsed = 1
    win._timer._tick()
    assert win._timer._time_label.get_text() == "00:01"

    for minutes in (25, 35, 90):
        win._timer.elapsed = minutes * 60
        win._timer._tick()
        assert not {"warning", "error"} & set(
            win._timer._time_label.get_css_classes())

    win._timer.elapsed = 3600
    win._timer._tick()
    assert win._timer._time_label.get_text() == "01:00:00"


@pytest.mark.parametrize("minutes, warns_at", [
    (5, 3 * 60 + 45),               # the last quarter of a short talk
    (20, 15 * 60),
    (60, 55 * 60),                  # and never more than five minutes
])
def test_the_clock_warns_near_the_end_and_not_before(presenter, minutes, warns_at):
    win = presenter(timer_minutes=minutes)
    timer = win._timer

    def colours(at):
        timer.elapsed = at
        timer._tick()
        return {"warning", "error"} & set(timer._time_label.get_css_classes())

    assert colours(1) == set()
    assert colours(warns_at - 1) == set()
    assert colours(warns_at) == {"warning"}
    assert colours(minutes * 60) == {"error"}


def test_counting_down_to_a_target_goes_negative_rather_than_stopping(presenter):
    win = presenter()
    win._timer.target_secs = 10 * 60

    win._timer.elapsed = 1
    win._timer._tick()
    assert win._timer._time_label.get_text() == "09:59"

    win._timer.elapsed = 10 * 60 + 1
    win._timer._tick()
    assert win._timer._time_label.get_text() == "-00:01"
    assert "error" in win._timer._time_label.get_css_classes()


def test_the_settings_come_from_the_prefs_not_the_window(presenter):
    win = presenter(timer_minutes=20, speaking_rate=140,
                    presenter_notes_font=28)
    assert win._timer.target_secs == 20 * 60
    assert win._timer._schedule == deck_schedule(win._slide_info, 140, 20 * 60)
    assert win._notes_font_size == 28


def test_a_new_notes_size_is_kept_in_the_prefs(presenter, monkeypatch):
    import presence.session as session_mod
    saved = []
    monkeypatch.setattr(session_mod, "save_presentation_prefs", saved.append)
    win = presenter(presenter_notes_font=22)
    win._notes_font_size = 26
    win._persist_notes_font()
    assert win._prefs.presenter_notes_font == 26
    assert saved[-1]["presenter_notes_font"] == 26


def test_a_tick_tells_the_main_window(presenter):
    win = presenter()
    win._timer.target_secs = 300
    seen = []
    win.connect("timer-tick", lambda _w, e, t: seen.append((e, t)))
    win._timer.elapsed = 42
    win._timer._tick()
    win._timer._tick()                       # the same second: said once
    assert seen == [(42, 300)]


def test_resetting_the_clock_clears_the_colours(presenter):
    win = presenter(timer_minutes=30)
    win._timer.elapsed = 40 * 60
    win._timer._tick()
    assert "error" in win._timer._time_label.get_css_classes()
    win._timer.reset()
    assert win._timer.elapsed == 0
    assert win._timer._time_label.get_text() == "30:00"
    assert "error" not in win._timer._time_label.get_css_classes()
    assert "warning" not in win._timer._time_label.get_css_classes()


def test_the_timer_starts_deferred_and_stops_with_the_window(presenter):
    win = presenter()
    win._deferred_start()
    assert win._timer._source is not None
    assert win._current == 0
    win.do_close_request()
    assert win._timer._source is None
    assert win._slideshow.closed == 1


# ── The script ────────────────────────────────────────────────────────────────

def test_the_whole_talk_is_one_document_with_a_section_per_slide(presenter):
    win = presenter()
    buf = win._script.get_buffer()
    text = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False)

    assert len(win._script._ranges) == 3
    assert len(win._script._marks) == 3
    for i in range(3):
        assert f"{i + 1} · Slide {i + 1} title" in text
        assert f"What to say over slide {i + 1}." in text
    # Sections run in order and do not overlap.
    for (_, end), (start, _) in zip(win._script._ranges, win._script._ranges[1:]):
        assert start >= end


def test_a_slide_with_nothing_to_say_is_named_not_left_blank(presenter):
    win = presenter(slide_info=_slides(2, notes=False))
    buf = win._script.get_buffer()
    text = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False)
    assert text.count("— nothing scripted —") == 2


def test_focusing_a_section_dims_the_rest(presenter):
    win = presenter()
    buf = win._script.get_buffer()
    dim = buf.get_tag_table().lookup("dim")

    win._script.focus_slide(1)
    lo, hi = win._script._ranges[1]

    inside = buf.get_iter_at_offset(lo + 1)
    assert not inside.has_tag(dim)
    before = buf.get_iter_at_offset(max(0, lo - 1))
    assert before.has_tag(dim)
    after = buf.get_iter_at_offset(hi + 1)
    assert after.has_tag(dim)


def test_focusing_out_of_range_leaves_the_script_alone(presenter):
    win = presenter()
    win._script.focus_slide(99)
    win._script.focus_slide(-1)


def test_resizing_the_script_keeps_the_place(presenter, monkeypatch):
    import presence.session as session
    monkeypatch.setattr(session, "save_presentation_prefs", lambda prefs: None)

    win = presenter(presenter_notes_font=22)
    win._go_to(1)

    win._on_font_increase()
    assert win._notes_font_size == 24
    assert win._current == 1

    for _ in range(20):
        win._on_font_increase()
    assert win._notes_font_size == 40        # clamped
    for _ in range(20):
        win._on_font_decrease()
    assert win._notes_font_size == 14        # clamped


def test_swapping_screens_asks_the_slideshow(presenter):
    win = presenter()
    win._swap_screens()
    assert win._slideshow.moved == 1


# ── Which screen the audience gets ────────────────────────────────────────────
#
# The whole mechanism is naming the output.  A bare fullscreen() passes a NULL
# output, which means "compositor, you choose", which means the screen the
# window is already on — so the slideshow opened on the editor's monitor and
# the swap button, which did the same thing twice with a pause between, moved
# nothing.  These pin that both paths name a monitor, and which one.

class FakeMonitor:
    """A GdkMonitor as far as the placement code is concerned: identity."""

    def __init__(self, connector: str) -> None:
        self.connector = connector

    def get_connector(self) -> str:
        return self.connector


class FakeMonitorList:
    """The GListModel of monitors, with only the two methods that are read."""

    def __init__(self, *connectors: str) -> None:
        self.monitors = [FakeMonitor(c) for c in connectors]

    def get_n_items(self) -> int:
        return len(self.monitors)

    def get_item(self, index: int):
        if 0 <= index < len(self.monitors):
            return self.monitors[index]
        return None


def _screens(win, *connectors: str, main_window_on=None):
    """
    Give `win` a fake set of screens and record how it fullscreens.

    Returns the list of calls: the connector name for a placed fullscreen,
    None for a bare one.  The distinction is the entire point.
    """
    monitors = FakeMonitorList(*connectors)
    calls: list = []

    # The screen the tests run on is one, so it began as a window beside.
    win._windowed = False
    win.placement._monitors = lambda: monitors
    win.placement._monitor_of_main_window = lambda: main_window_on
    win.fullscreen_on_monitor = lambda m: calls.append(m.get_connector())
    win.fullscreen = lambda: calls.append(None)
    return calls


def test_placement_names_the_screen_the_main_window_is_not_on(slideshow):
    win = slideshow(n_slides=2)
    calls = _screens(win, "eDP-1", "HDMI-1", main_window_on=0)

    win.placement._place_on_other_monitor()

    assert calls == ["HDMI-1"]          # named, and not the editor's screen
    assert win.placement._monitor_index == 1


def test_placement_guesses_the_last_screen_when_the_main_one_is_unknown(slideshow):
    # get_monitor_at_surface() can answer None; the first monitor is the one
    # the main window is likeliest to be on, so the last is the better guess.
    win = slideshow(n_slides=2)
    calls = _screens(win, "eDP-1", "HDMI-1", "DP-2", main_window_on=None)

    win.placement._place_on_other_monitor()

    assert calls == ["DP-2"]


def test_swap_walks_every_screen(slideshow):
    win = slideshow(n_slides=2)
    calls = _screens(win, "eDP-1", "HDMI-1", "DP-2", main_window_on=0)
    win.placement._place_on_other_monitor()

    win.move_to_other_monitor()
    win.move_to_other_monitor()
    win.move_to_other_monitor()

    # Placed on HDMI-1, then round the list and back — with three screens the
    # button has to reach the third, which "the other monitor" never could.
    assert calls == ["HDMI-1", "DP-2", "eDP-1", "HDMI-1"]


def test_swap_before_placement_starts_off_the_main_window(slideshow):
    # If placement fell back to an unnamed fullscreen there is no index to
    # advance from, and the swap still has to move somewhere useful.
    win = slideshow(n_slides=2)
    calls = _screens(win, "eDP-1", "HDMI-1", main_window_on=0)

    win.move_to_other_monitor()

    assert calls == ["HDMI-1"]


def test_a_vanished_screen_falls_back_rather_than_raising(slideshow):
    # A monitor can be unplugged between choosing an index and using it.
    win = slideshow(n_slides=2)
    calls = _screens(win, "eDP-1", "HDMI-1", main_window_on=0)

    win.placement._fullscreen_on(7)

    assert calls == [None]
    assert win.placement._monitor_index is None


def test_the_main_windows_screen_is_unknown_without_a_main_window(slideshow):
    win = slideshow(n_slides=2)
    assert win.placement._monitor_of_main_window() is None


# ── Pausing, and the time on this slide ───────────────────────────────────────

from gi.repository import Gdk  # noqa: E402

class _Time:
    def __init__(self):
        self.now = 500.0

    def __call__(self):
        return self.now


def _with_fake_time(win):
    """Swap the presenter's clock source for one the test moves by hand."""
    t = _Time()
    win._timer._clock._now = t
    return t


def test_p_pauses_the_clock_and_resumes_it(presenter):
    win = presenter()
    win._deferred_start()
    t = _with_fake_time(win)
    win._timer._clock.seek(0)
    t.now += 20
    assert win._on_key(None, Gdk.KEY_p, 0, 0) is True
    assert not win._timer._clock.running
    assert "timer-paused" in win._timer._time_label.get_css_classes()
    assert win._pause_btn.get_icon_name() == "media-playback-start-symbolic"
    t.now += 300
    win._timer._tick()
    assert win._timer.elapsed == 20
    win._on_key(None, Gdk.KEY_p, 0, 0)
    assert win._timer._clock.running
    assert "timer-paused" not in win._timer._time_label.get_css_classes()
    t.now += 1
    assert win._timer.elapsed == 21


def test_time_on_slide_starts_again_on_a_new_slide_not_a_new_step(presenter):
    info = _slides(2, pages=[1, 2])
    info[0]["step_pages"] = [0, 1]
    info[1]["step_pages"] = [2]
    win = presenter(slide_info=info)
    win._deferred_start()
    t = _with_fake_time(win)
    win._timer._clock.seek(0)
    win._timer._slide_began = 0.0
    t.now += 40
    win._go_to_stop(1)                 # second step of the same slide
    win._timer._tick()
    assert win._on_slide_label.get_text() == "0:40 on this slide"
    win._go_to_stop(2)                 # the next slide
    t.now += 7
    win._timer._tick()
    assert win._on_slide_label.get_text() == "0:07 on this slide"


def test_the_time_of_day_is_shown(presenter):
    win = presenter()
    win._timer._tick()
    assert ":" in win._time_of_day_label.get_text()


# ── Every slide at once ───────────────────────────────────────────────────────

def test_g_opens_the_overview_on_the_current_slide(presenter):
    win = presenter(slide_info=_slides(4))
    win._go_to(2)
    shown = list(win._slideshow.shown)
    assert win._on_key(None, Gdk.KEY_g, 0, 0) is True
    assert win.overview_open
    picked = win._overview.get_selected_children()
    assert [c.get_index() for c in picked] == [2]
    assert "current" in win._overview.slides[2].get_css_classes()
    # The room keeps its slide while the speaker looks.
    assert win._slideshow.shown == shown


def test_picking_a_slide_takes_the_room_there_and_closes_the_grid(presenter):
    win = presenter(slide_info=_slides(4))
    win._open_overview()
    win._overview.emit("child-activated", win._overview.slides[3])
    assert not win.overview_open
    assert win._current == 3
    assert win._slideshow.shown[-1] == win._route.first_stop(3)


def test_escape_and_g_close_the_overview_without_moving(presenter):
    win = presenter(slide_info=_slides(4))
    win._go_to(1)
    for key in (Gdk.KEY_Escape, Gdk.KEY_g):
        win._open_overview()
        shown = list(win._slideshow.shown)
        assert win._on_key(None, key, 0, 0) is True
        assert not win.overview_open
        assert win._current == 1
        assert win._slideshow.shown == shown
    # Escape closed the grid, not the talk.
    assert win._slideshow.closed == 0


def test_the_overview_leaves_arrow_keys_to_the_grid(presenter):
    win = presenter(slide_info=_slides(4))
    win._open_overview()
    assert win._on_key(None, Gdk.KEY_Right, 0, 0) is False
    assert win._current == 0


# ── The audience screen takes keys too ────────────────────────────────────────

class _RecordingPresenter:
    def __init__(self):
        self.keys = []

    def handle_key(self, keyval, state=0):
        self.keys.append(keyval)
        return True


def test_the_audience_screen_forwards_its_keys(slideshow):
    """A clicker sends Page Down to whichever window has focus."""
    win = slideshow(n_slides=3)
    win._presenter = _RecordingPresenter()
    assert win._on_key(None, Gdk.KEY_Page_Down, 0, 0) is True
    assert win._presenter.keys == [Gdk.KEY_Page_Down]


def test_the_audience_screen_has_a_key_controller(slideshow):
    win = slideshow(n_slides=3)
    controllers = win.observe_controllers()
    kinds = [type(controllers.get_item(i)).__name__
             for i in range(controllers.get_n_items())]
    assert "EventControllerKey" in kinds


def test_a_closing_audience_screen_ignores_keys(slideshow):
    win = slideshow(n_slides=3)
    rec = _RecordingPresenter()
    win._presenter = rec
    win._closing = True
    assert win._on_key(None, Gdk.KEY_Right, 0, 0) is False
    assert rec.keys == []


# ── Rehearsing ────────────────────────────────────────────────────────────────

def test_a_rehearsal_times_each_slide_and_hands_the_times_back(gtk, monkeypatch):
    from presence.presenter import NoAudience
    reported = []
    parent = gtk.Window()
    win = PresenterWindow(html_uri="", slide_info=_slides(3), thumbnails=[],
                          parent_window=parent, prefs=PresentationPrefs(),
                          rehearse=True, on_rehearsed=reported.append)
    try:
        assert isinstance(win._slideshow, NoAudience), "no audience screen"
        assert win.get_title() == "Rehearsal"
        win._deferred_start()
        t = _with_fake_time(win)
        win._timer._clock.seek(0)
        win._timer._slide_began = 0.0
        t.now += 30
        win._go_to(1)
        t.now += 1                        # passing through, not presenting
        win._go_to(2)
        t.now += 45
        win.do_close_request()
        assert reported == [[30.0, None, 45.0]]
        win.do_close_request()           # once, not twice
        assert len(reported) == 1
    finally:
        win.destroy()
        parent.destroy()


def test_a_talk_is_not_a_rehearsal(presenter):
    win = presenter()
    win._on_rehearsed = lambda m: pytest.fail("a talk reported a rehearsal")
    win.do_close_request()


def test_rehearsed_times_sit_beside_the_estimate(presenter):
    info = _slides(2)
    win = presenter(slide_info=info)
    win._timer._rehearsed = [52.0, None]
    win._go_to(0)
    assert win._slide_time_label.get_text().endswith(" · 0:52 rehearsed")
    win._go_to(1)
    assert "rehearsed" not in win._slide_time_label.get_text()


def test_the_pace_says_where_the_clock_stands_against_the_rehearsal(presenter):
    win = presenter(slide_info=_slides(3))
    win._timer._rehearsed = [60.0, 60.0, None]
    win._go_to(1)                     # slide 2 ran 60–120 s last time
    win._timer.elapsed = 30
    win._timer._update_pace()
    assert win._timer._pace_label.get_text().endswith("0:30 ahead of rehearsal")
    win._timer.elapsed = 90
    win._timer._update_pace()
    assert win._timer._pace_label.get_text().endswith("as rehearsed")
    win._timer.elapsed = 150
    win._timer._update_pace()
    assert win._timer._pace_label.get_text().endswith("0:30 behind rehearsal")
    win._go_to(2)                     # a hole in the rehearsal: say nothing
    win._timer._update_pace()
    assert "rehearsal" not in win._timer._pace_label.get_text()


# ── One screen ────────────────────────────────────────────────────────────────

class _Rect:
    def __init__(self, w, h):
        self.width, self.height = w, h


class _Monitor:
    def __init__(self, w=1920, h=1080):
        self._g = _Rect(w, h)

    def get_geometry(self):
        return self._g


class _Monitors:
    def __init__(self, n):
        self._items = [_Monitor() for _ in range(n)]

    def get_n_items(self):
        return len(self._items)

    def get_item(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None


def test_one_screen_opens_the_audience_view_beside_the_presenter(slideshow, monkeypatch):
    win = slideshow(n_slides=2)
    monkeypatch.setattr(win.placement, "_monitors", lambda: _Monitors(1))
    fullscreened = []
    monkeypatch.setattr(win, "fullscreen", lambda: fullscreened.append(True))
    win.placement._place_on_other_monitor()
    assert fullscreened == [], "one screen must not be covered"
    assert win._windowed
    assert win._chrome.get_reveal_top_bars(), "a window needs its header bar"
    width, height = win.get_default_size()
    assert width == 960
    assert abs(height - (960 * 9 / 16 + 47)) <= 1


def test_two_screens_still_fullscreen_on_the_other(slideshow, monkeypatch):
    win = slideshow(n_slides=2)
    win._windowed = False       # the screen the tests run on is only one
    monkeypatch.setattr(win.placement, "_monitors", lambda: _Monitors(2))
    monkeypatch.setattr(win.placement, "_monitor_of_main_window", lambda: 0)
    placed = []
    monkeypatch.setattr(win.placement, "_fullscreen_on", placed.append)
    win.placement._place_on_other_monitor()
    assert placed == [1]
    assert not win._windowed


def test_f11_and_escape_belong_to_the_window_on_one_screen(slideshow, monkeypatch):
    win = slideshow(n_slides=2)
    rec = _RecordingPresenter()
    win._presenter = rec
    win._windowed = True
    toggles = []
    monkeypatch.setattr(win, "toggle_fullscreen", lambda: toggles.append(True))
    assert win._on_key(None, Gdk.KEY_F11, 0, 0) is True
    assert toggles == [True]
    monkeypatch.setattr(win, "is_fullscreen", lambda: True)
    left = []
    monkeypatch.setattr(win, "unfullscreen", lambda: left.append(True))
    assert win._on_key(None, Gdk.KEY_Escape, 0, 0) is True
    assert left == [True] and rec.keys == [], "Escape gave the screen back"
    monkeypatch.setattr(win, "is_fullscreen", lambda: False)
    win._on_key(None, Gdk.KEY_Escape, 0, 0)
    assert rec.keys == [Gdk.KEY_Escape], "windowed, Escape is the presenter's"


def test_swap_on_one_screen_fills_it(slideshow, monkeypatch):
    win = slideshow(n_slides=2)
    monkeypatch.setattr(win.placement, "_monitors", lambda: _Monitors(1))
    toggles = []
    monkeypatch.setattr(win, "toggle_fullscreen", lambda: toggles.append(True))
    win.move_to_other_monitor()
    assert toggles == [True]
