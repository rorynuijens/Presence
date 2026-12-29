"""
test_crossfade.py — The audience screen can fade from one stop to the next.

A cut is the default.  With "Crossfade between slides" on in Preferences,
the audience window's two pictures take turns: the next page goes into the
hidden one and the stack crossfades to it.  It cuts anyway while the system
asks for less motion, and it never fades a stop into itself, which is what
happens when the prefetched page of the slide already on screen arrives.
"""

import io

import pytest

pytest.importorskip("gi")
PIL = pytest.importorskip("PIL.Image")

from presence.presenter import CROSSFADE_MS, SlideshowWindow  # noqa: E402
from presence.prefs import PresentationPrefs  # noqa: E402
from tests.test_presenter import FakeSlideshow, _slides  # noqa: E402


def _png(shade: int) -> bytes:
    buf = io.BytesIO()
    PIL.new("RGB", (32, 18), (shade, shade, shade)).save(buf, "PNG")
    return buf.getvalue()


def _page(shade: int):
    from presence.app_utils import png_bytes_to_texture
    return png_bytes_to_texture(_png(shade))


@pytest.fixture
def show(gtk):
    made = []

    def build(crossfade: bool, n: int = 3):
        win = SlideshowWindow(pdf_path=None, n_steps=n, presenter_window=None,
                              parent_window=None, crossfade=crossfade)
        win._pages.kept = {i: _page(40 * i) for i in range(n)}
        made.append(win)
        return win

    yield build
    for win in made:
        win.close_by_presenter()


@pytest.fixture
def system(gtk):
    """The GTK settings a test changes, put back afterwards."""
    settings = gtk.Settings.get_default()
    names = ["gtk-enable-animations"]
    if settings.find_property("gtk-interface-reduced-motion") is not None:
        names.append("gtk-interface-reduced-motion")
    saved = {name: settings.get_property(name) for name in names}
    settings.set_property("gtk-enable-animations", True)
    yield settings
    for name, value in saved.items():
        settings.set_property(name, value)


def _transition(win):
    from gi.repository import Gtk
    return win._stack.get_transition_type() == Gtk.StackTransitionType.CROSSFADE


def test_by_default_a_new_slide_cuts(show, system):
    win = show(crossfade=False)
    win.show_step(0)
    first = win._stack.get_visible_child()
    win.show_step(1)
    assert not _transition(win)
    assert win._stack.get_visible_child() is first
    assert first.get_paintable() is not None


def test_with_the_fade_on_a_new_slide_fades_in_over_the_last(show, system):
    win = show(crossfade=True)
    win.show_step(0)
    before = win._stack.get_visible_child()
    old = before.get_paintable()
    win.show_step(1)
    after = win._stack.get_visible_child()

    assert _transition(win)
    assert win._stack.get_transition_duration() == CROSSFADE_MS
    assert after is not before
    # The old slide stays in the picture it fades out of.
    assert before.get_paintable() is old
    assert after.get_paintable() is not old
    assert win._picture is after

    win._pages.kept[2] = _page(80)
    win.show_step(2)                 # and back into the first picture
    assert win._stack.get_visible_child() is before


def test_the_same_slide_shown_again_is_replaced_in_place(show, system):
    win = show(crossfade=True)
    win.show_step(1)
    shown = win._stack.get_visible_child()
    win.set_blank("#000000")
    win.set_blank(None)
    assert win._stack.get_visible_child() is shown
    assert not _transition(win)


def test_the_first_slide_does_not_fade_in_from_nothing(show, system):
    win = show(crossfade=True)
    first = win._stack.get_visible_child()
    win.show_step(0)
    assert win._stack.get_visible_child() is first
    assert not _transition(win)


def test_coming_back_from_blank_is_a_cut(show, system):
    win = show(crossfade=True)
    win.show_step(1)
    win.set_blank("#000000")
    win.set_blank(None)
    assert not _transition(win)
    assert win._picture.get_paintable() is not None


def test_animations_off_means_a_cut(show, system):
    system.set_property("gtk-enable-animations", False)
    win = show(crossfade=True)
    win.show_step(0)
    first = win._stack.get_visible_child()
    win.show_step(1)
    assert win._stack.get_visible_child() is first
    assert not _transition(win)


def test_reduced_motion_means_a_cut(show, system, gtk):
    if system.find_property("gtk-interface-reduced-motion") is None:
        pytest.skip("this GTK has no reduced-motion setting")
    system.set_property("gtk-interface-reduced-motion", gtk.ReducedMotion.REDUCE)
    win = show(crossfade=True)
    win.show_step(0)
    first = win._stack.get_visible_child()
    win.show_step(1)
    assert win._stack.get_visible_child() is first


# ── The setting reaches the audience screen ──────────────────────────────────

@pytest.mark.parametrize("on", [False, True])
def test_the_presenter_hands_the_setting_to_the_audience_screen(
        gtk, monkeypatch, on):
    from presence.presenter import PresenterWindow
    monkeypatch.setattr("presence.presenter.presenter_window.SlideshowWindow", FakeSlideshow)
    parent = gtk.Window()
    win = PresenterWindow(html_uri="file:///nonexistent.html",
                          slide_info=_slides(), thumbnails=[],
                          parent_window=parent,
                          prefs=PresentationPrefs(crossfade=on))
    try:
        assert win._slideshow.kwargs["crossfade"] is on
    finally:
        win.do_close_request()
        win.destroy()
        parent.destroy()


def test_the_setting_is_saved_and_read_back(monkeypatch, tmp_path):
    from presence import session
    PresentationPrefs().update(crossfade=True)
    assert session.load_presentation_prefs()["crossfade"] is True
    assert PresentationPrefs.load().crossfade is True


# ── Asking the system, once, in one place ────────────────────────────────────

def test_the_system_check(system, gtk):
    from presence.motion import reduces_motion
    assert reduces_motion(system) is (
        system.find_property("gtk-interface-reduced-motion") is not None
        and system.get_property("gtk-interface-reduced-motion")
        == gtk.ReducedMotion.REDUCE)
    system.set_property("gtk-enable-animations", False)
    assert reduces_motion(system) is True


# ── The switch in Preferences ────────────────────────────────────────────────

from tests.test_settings_dialog import settings  # noqa: E402,F401


@pytest.mark.parametrize("reduce", [False, True])
def test_the_switch_says_when_the_system_will_keep_it_still(
        settings, system, gtk, reduce):
    if system.find_property("gtk-interface-reduced-motion") is None:
        pytest.skip("this GTK has no reduced-motion setting")
    system.set_property("gtk-interface-reduced-motion",
                        gtk.ReducedMotion.REDUCE if reduce
                        else gtk.ReducedMotion.NO_PREFERENCE)
    dialog = settings()
    row = dialog._crossfade_row
    assert row.get_title() == "Crossfade between slides"
    assert ("set to reduce motion" in row.get_subtitle()) is reduce


def test_the_switch_reaches_the_prefs(settings, system):
    dialog = settings()
    assert dialog._crossfade_row.get_active() is False
    dialog._crossfade_row.set_active(True)
    assert dialog._test_prefs.crossfade is True
    assert dialog._test_pres_saves[-1]["crossfade"] is True
