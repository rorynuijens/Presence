"""
timer.py — The clock of a talk, and what it says about the talk.

How long it has run, whether that is the right amount for the slide it is
on, and how long each slide has been up.
"""

from __future__ import annotations

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, GObject, Gtk

from ..i18n import _
from ..resources import ui_path
from ..slides.rehearsal import MIN_SECONDS, format_seconds
from ..slides.script import deck_schedule
from ..talk_clock import TalkClock


def time_of_day() -> str:
    """Now, as hours and minutes, in the clock format the desktop uses."""
    now = GLib.DateTime.new_now_local()
    return now.format("%l:%M %p").strip() if _twelve_hour() else now.format("%H:%M")


def _twelve_hour() -> bool:
    """Whether GNOME is set to a 12-hour clock; 24-hour when it cannot say."""
    try:
        source = Gio.SettingsSchemaSource.get_default()
        if source is None or source.lookup("org.gnome.desktop.interface", True) is None:
            return False
        return (Gio.Settings.new("org.gnome.desktop.interface")
                .get_string("clock-format") == "12h")
    except Exception:
        return False


def _mmss(secs: float) -> str:
    m, s = divmod(max(0, int(secs)), 60)
    return f"{m}:{s:02d}"


def _hhmmss(secs: int) -> str:
    m, s = divmod(secs, 60)
    h, m = divmod(m, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


@Gtk.Template(resource_path=ui_path("talk-timer"))
class TalkTimer(Gtk.Box):
    """
    The time and the pace; it also knows how long this slide has been up.

    Signals:
        shown            the labels were just brought up to date
        second (int)     another whole second of talk has gone by
    """

    __gtype_name__ = "PresenceTalkTimer"

    __gsignals__ = {
        "shown":  (GObject.SignalFlags.RUN_FIRST, None, ()),
        "second": (GObject.SignalFlags.RUN_FIRST, None, (int,)),
    }

    _clock_icon:     Gtk.Image = Gtk.Template.Child("clock_icon")
    _time_label:     Gtk.Label = Gtk.Template.Child("time_label")
    _pace_label:     Gtk.Label = Gtk.Template.Child("pace_label")

    def __init__(self) -> None:
        super().__init__()
        self._slide_info: list[dict] = []
        #: The slide on screen.
        self.slide = 0
        # And the one the talk has got to: another one during a skipped slide.
        self._place = 0
        #: How long the talk should take, in seconds; 0 counts up only.
        self.target_secs = 0
        # The clock, read rather than counted (talk_clock.py), and where it
        # stood when the current slide came up.
        self._clock       = TalkClock()
        self._slide_began = 0.0
        self._last_second = -1
        self._shown_seconds = (-1, -1)
        self._source: int | None = None
        # Second each slide is due to end, cumulative from the start.
        self._schedule: list[int] = []
        # What the last rehearsal measured, per slide (None where it did not
        # reach), and the time spent on each slide in this run.
        self._rehearsed: list[float | None] = []
        self._spent: list[float] = []

    def load(self, slide_info: list[dict], wpm: int, target_secs: int,
             rehearsed: list[float | None] | None) -> None:
        """
        Take the deck the clock is measured against.

        *wpm* is the speaking rate the strip's estimates use, so the pace
        here and the strip do not disagree about the deck.
        """
        n = len(slide_info)
        self._slide_info = slide_info
        self.target_secs = target_secs
        self._schedule   = deck_schedule(slide_info, wpm, target_secs)
        self._rehearsed  = (list(rehearsed)
                            if rehearsed is not None and len(rehearsed) == n
                            else [None] * n)
        self._spent = [0.0] * n

    # ── The clock ─────────────────────────────────────────────────────────────

    @property
    def elapsed(self) -> int:
        """Whole seconds of talk so far, read off the clock."""
        return int(self._clock.elapsed())

    @elapsed.setter
    def elapsed(self, seconds: int) -> None:
        self._clock.seek(seconds)

    @property
    def paused(self) -> bool:
        """
        Whether the clock was stopped.

        Not started yet is not paused: the button should offer to pause it.
        """
        return not self._clock.running and self._source is not None

    def start(self) -> None:
        """Start the clock and keep the labels up to date."""
        self._clock.start()
        # Four times a second, though the labels change once: the clock is
        # read, not counted, so how often this runs only decides how soon a
        # new second shows, never whether one is lost.
        self._source = GLib.timeout_add(250, self._tick)
        self._tick()

    def stop(self) -> None:
        """The window is closing."""
        if self._source is not None:
            GLib.source_remove(self._source)
            self._source = None

    def toggle_pause(self) -> None:
        """Stop the clock for a question, and start it again after."""
        self._clock.toggle()
        if self.paused:
            self._time_label.add_css_class("timer-paused")
        else:
            self._time_label.remove_css_class("timer-paused")
        self._show_time()

    def reset(self) -> None:
        """Back to zero, and with it what this run measured so far."""
        self._clock.reset()
        self._slide_began = 0.0
        self._spent = [0.0] * len(self._spent)
        self._last_second = -1
        self._show_time()

    def _tick(self) -> bool:
        # Nothing on screen changes between two seconds of either count.
        if self._seconds() != self._shown_seconds:
            self._show_time()
        return GLib.SOURCE_CONTINUE

    def _seconds(self) -> tuple[int, int]:
        """Whole seconds of the talk, and of the slide on screen."""
        now = self._clock.elapsed()
        return int(now), int(now - self._slide_began)

    def _show_time(self) -> None:
        """Put the clock and the pace on screen."""
        elapsed, _on_slide = self._shown_seconds = self._seconds()

        if self.target_secs > 0:
            # Counting down, and past zero when the talk overruns.
            remaining = self.target_secs - elapsed
            sign = "-" if remaining < 0 else ""
            self._time_label.set_text(sign + _hhmmss(abs(remaining)))
        else:
            self._time_label.set_text(_hhmmss(elapsed))

        # Without a target there is no time by which to be done.
        if self.target_secs > 0 and remaining <= 0:
            self._warn("error", _("The time is up"))
        elif self.target_secs > 0 and remaining <= self._warn_from():
            self._warn("warning", _("The time is nearly up"))
        else:
            self._warn("", "")

        self._update_pace()
        self.emit("shown")

        # Once a second, not once a tick.
        if elapsed != self._last_second:
            self._last_second = elapsed
            self.emit("second", elapsed)

    def _warn(self, colour: str, said: str) -> None:
        """
        Colour the clock, and say the same without the colour.

        Past the end the time has a minus sign as well.
        """
        if said == (self._time_label.get_tooltip_text() or ""):
            return
        for name in ("warning", "error"):
            self._time_label.remove_css_class(name)
        if colour:
            self._time_label.add_css_class(colour)
        self._clock_icon.set_from_icon_name(
            "dialog-warning-symbolic" if said else "alarm-symbolic")
        self._time_label.set_tooltip_text(said)
        self._time_label.update_property(
            [Gtk.AccessibleProperty.DESCRIPTION], [said])

    def _warn_from(self) -> float:
        """
        How many seconds before the end the clock says that it is near.

        Five minutes, or the last quarter of a talk shorter than twenty: a
        talk of five minutes is not nearly over when it begins.
        """
        return min(5 * 60, self.target_secs / 4)

    def on_slide(self) -> str:
        """How long the slide on screen has been up."""
        return _("{time} on this slide").format(time=_mmss(self._seconds()[1]))

    # ── The slides ────────────────────────────────────────────────────────────

    def move_to(self, slide: int) -> None:
        """
        Slide *slide* came up.

        A new slide starts its own count; a step of the same one does not.
        """
        if slide != self.slide:
            self._bank_slide_time()
        self.slide = slide
        if not self._skipped(slide):
            self._place = slide
        self._update_pace()

    def _skipped(self, slide: int) -> bool:
        return (0 <= slide < len(self._slide_info)
                and bool(self._slide_info[slide].get("skipped")))

    def _bank_slide_time(self) -> None:
        """Add the time since the current slide came up to its total."""
        now = self._clock.elapsed()
        if 0 <= self.slide < len(self._spent):
            self._spent[self.slide] += max(0.0, now - self._slide_began)
        self._slide_began = now

    def rehearsal_times(self) -> list[float | None]:
        """
        What this run measured, per slide: None for a slide passed through.

        A slide counts once it has been up for ``MIN_SECONDS`` in all — the
        speaker skipping ahead to find their place has not rehearsed the
        slides on the way.
        """
        self._bank_slide_time()
        return [round(s, 1) if s >= MIN_SECONDS else None for s in self._spent]

    def slide_time(self) -> str:
        """What the current slide is scheduled to take, and what it took."""
        i = self.slide
        if not 0 <= i < len(self._schedule):
            return ""
        secs = self._schedule[i] - (self._schedule[i - 1] if i > 0 else 0)
        if secs <= 0:
            return ""
        scripted = bool(self._slide_info[i].get("notes", "").strip())
        said = (_("{time} of script").format(time=_mmss(secs)) if scripted
                else _("{time} estimated").format(time=_mmss(secs)))
        # Beside the estimate, not instead of it: the script says what the
        # slide should take, the rehearsal what it did.
        rehearsed = self._rehearsed[i]
        if rehearsed is not None:
            said += " · " + _("{time} rehearsed").format(
                time=format_seconds(rehearsed))
        return said

    # ── Pace ──────────────────────────────────────────────────────────────────

    def _update_pace(self) -> None:
        """
        Say whether the clock and the script agree about where you are.

        Compared against a window rather than a point: a slide is due to
        run from one second to another, and anywhere inside that is on
        pace.  Being told you are four seconds adrift is noise.

        A skipped slide has no place in the script, so while one is shown
        this goes by the slide the talk was at.
        """
        self._pace_label.remove_css_class("ahead")
        self._pace_label.remove_css_class("behind")

        if not self._schedule or self._schedule[-1] <= 0:
            self._pace_label.set_text("")     # nothing to be measured against
            return

        i         = self._place if self._skipped(self.slide) else self.slide
        due_end   = self._schedule[i]
        due_start = self._schedule[i - 1] if i > 0 else 0

        if self.elapsed < due_start:
            said = _("{time} ahead").format(time=_mmss(due_start - self.elapsed))
            self._pace_label.add_css_class("ahead")
        elif self.elapsed > due_end:
            said = _("{time} behind").format(time=_mmss(self.elapsed - due_end))
            self._pace_label.add_css_class("behind")
        else:
            said = _("on pace")
        against = self._against_rehearsal()
        self._pace_label.set_text(f"{said} · {against}" if against else said)

    def _against_rehearsal(self) -> str:
        """
        Where the clock stands against the last rehearsal, if it reached here.

        Only when every slide up to this one was rehearsed: a cumulative
        time with a hole in it is not a time the speaker ever took.  Inside
        the window this slide took last time counts as level.
        """
        i = self._place if self._skipped(self.slide) else self.slide
        reached = [t for slide, t in enumerate(self._rehearsed[:i + 1])
                   if not self._skipped(slide)]
        upto = [t for t in reached if t is not None]
        if not upto or len(upto) != len(reached):
            return ""
        end = sum(upto)
        start = end - upto[-1]
        if self.elapsed < start:
            return _("{time} ahead of rehearsal").format(
                time=_mmss(start - self.elapsed))
        if self.elapsed > end:
            return _("{time} behind rehearsal").format(
                time=_mmss(self.elapsed - end))
        return _("as rehearsed")
