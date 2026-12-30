"""
test_without_seeing.py — Presence with a screen reader, large text or high contrast (I62).

Found by listing what a screen reader is told in each window, and by looking
at them with large text and with high contrast.  Pinned here:

*  The text, the strip, each slide, the script and the sliders have a name.
*  Nothing is said by a colour alone: the clock, a slide without notes, and
   the marks on a picture, which can be of any colour.
*  Large text makes the strip a drawer in time, and grows with the presenter.
"""

import re
from pathlib import Path

import pytest

pytest.importorskip("gi")

from tests.test_any_size import win  # noqa: E402, F401
from tests.test_presenter import presenter  # noqa: E402, F401

UI = Path(__file__).resolve().parent.parent / "src" / "presence" / "ui"


def _named(widget) -> bool:
    """Whether *widget* has a name of its own for a screen reader."""
    from gi.repository import Gtk
    return Gtk.test_accessible_has_property(widget, Gtk.AccessibleProperty.LABEL)


# ── Names ─────────────────────────────────────────────────────────────────────

def test_the_text_and_the_strip_have_names(win):  # noqa: F811
    assert _named(win.editor._view)
    assert _named(win.sidebar._list)


def test_the_inspectors_controls_have_names(win):  # noqa: F811
    assert _named(win._inspector.theme_panel._logo_scale)
    for blp, control in (("image-panel", "Gtk.Scale opacity_scale"),
                         ("image-panel", "Gtk.ColorDialogButton tint_btn"),
                         ("presenter-window", "$PresenceTeleprompter script")):
        body = (UI / f"{blp}.blp").read_text().split(control + " {")[1][:600]
        assert "accessibility {" in body, control


@pytest.fixture
def row(gtk):
    from presence.model import parse_deck
    from presence.sidebar import Sidebar
    bar = Sidebar()
    bar.update_from_conversion([{}], [None], parse_deck("# A talk\n\nfive words are on here"))
    row = bar._rows[0]
    row.strip = bar                     # a row does not hold its strip
    return row


def test_a_slide_is_heard_as_one_sentence(row):
    stats = row._stats_label.get_label()
    assert stats.endswith(" · no notes")
    assert _named(row)
    assert row.spoken() == f"Slide 1: A talk. {stats}"
    row.set_overflow(True)
    row.set_stale(True)
    assert row.spoken() == (
        f"Slide 1: A talk. {row._overflow_badge.get_tooltip_text()}. "
        f"{row._stale_icon.get_tooltip_text()}. {stats}")
    row.set_overflow(False)
    row.set_stale(False)
    row.set_number(3)
    assert row.spoken() == f"Slide 3: A talk. {stats}"


def test_a_slide_with_notes_does_not_say_it_has_none(gtk):
    from presence.model import parse_deck
    from presence.sidebar import Sidebar
    bar = Sidebar()
    bar.update_from_conversion([{}], [None], parse_deck("# A\n\n^^^\nhello all"))
    assert "no notes" not in bar._rows[0]._stats_label.get_label()


# ── Not by colour alone ───────────────────────────────────────────────────────

def test_a_mark_on_a_picture_has_its_own_background(row):
    for mark in (row._overflow_badge, row._stale_icon):
        assert mark.has_css_class("slide-mark")


@pytest.mark.parametrize("elapsed, colour, said, icon", [
    (0, None, None, "alarm-symbolic"),
    (1000, "warning", "The time is nearly up", "dialog-warning-symbolic"),
    (1201, "error", "The time is up", "dialog-warning-symbolic"),
])
def test_the_clock_says_in_words_what_its_colour_says(gtk, elapsed, colour, said, icon):
    from presence.presenter.timer import TalkTimer
    timer = TalkTimer()
    timer.load([{"title": "A"}], 110, 1200, None)
    timer.elapsed = elapsed
    timer._show_time()
    label = timer._time_label
    assert [c for c in ("warning", "error") if label.has_css_class(c)] == (
        [colour] if colour else [])
    assert label.get_tooltip_text() == said
    assert timer._clock_icon.get_icon_name() == icon
    # And back, after a reset.
    timer.reset()
    assert label.get_tooltip_text() is None
    assert timer._clock_icon.get_icon_name() == "alarm-symbolic"
    assert not label.has_css_class("error")


def test_the_presenters_pictures_say_which_slide_they_are(presenter):  # noqa: F811
    window = presenter()
    window._go_to(0)
    assert window._current_picture.get_alternative_text()
    assert (window._next_picture.get_alternative_text()
            != window._current_picture.get_alternative_text())


# ── Large text ────────────────────────────────────────────────────────────────

@pytest.fixture
def text_scale(gtk):
    settings = gtk.Settings.get_default()
    before = settings.get_property("gtk-xft-dpi")

    def scale(factor: float) -> None:
        settings.set_property("gtk-xft-dpi", int(96 * 1024 * factor))
    scale(1.0)
    yield scale
    settings.set_property("gtk-xft-dpi", before)


def _narrow_below(win) -> int:  # noqa: F811
    return int(re.search(r"max-width: (\d+)", win._narrow_bp.get_condition().to_string())[1])


def test_the_strip_gives_way_sooner_when_the_text_is_large(win, text_scale):  # noqa: F811
    from gi.repository import Adw
    text_scale(1.0)
    assert _narrow_below(win) == 340 + 540
    text_scale(2.0)
    assert _narrow_below(win) == 340 + 2 * 540
    # The strip itself is pictures, which do not grow.
    assert win._left_split.get_sidebar_width_unit() == Adw.LengthUnit.PX


def test_a_closed_window_no_longer_follows_the_text_size(win):  # noqa: F811
    win.layout.stop()
    assert win.layout._text_handler is None
    win.layout.stop()                   # closing twice is harmless


def test_the_presenters_small_text_grows_with_the_desktops():
    from presence.presenter import stage_style
    for css in (stage_style._CSS, stage_style._CONTRAST_CSS):
        assert not re.search(r"font-size:\s*\d+px", css)


# ── High contrast ─────────────────────────────────────────────────────────────

def _contrast(colour: str, on: str = "#111111") -> float:
    from presence.slides.colours import contrast_ratio
    return contrast_ratio(colour, on)


@pytest.mark.parametrize("high", [False, True])
def test_high_contrast_makes_the_whole_script_readable(gtk, monkeypatch, high):
    from presence.presenter import teleprompter
    monkeypatch.setattr(teleprompter, "high_contrast", lambda: high)
    script = teleprompter.Teleprompter()
    table = script.get_buffer().get_tag_table()
    for name in ("dim", "placeholder"):
        rgba = table.lookup(name).get_property("foreground-rgba")
        hexed = "#" + "".join(f"{round(c * 255):02x}" for c in (rgba.red, rgba.green, rgba.blue))
        assert (_contrast(hexed) >= 7) == high
