"""
timer.py — The clock of a talk, and what it says about the talk.

How long it has run, whether that is the right amount for the slide it is
on, and how long each slide has been up.
"""

from __future__ import annotations

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, GObject, Gtk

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
    The time, the pace and the time on this slide.

    Signals:
        shown            the labels were just brought up to date
        second (int)     another whole second of talk has gone by
    """

    __gtype_name__ = "PresenceTalkTimer"

    __gsignals__ = {
        "shown":  (GObject.SignalFlags.RUN_FIRST, None, ()),
        "second": (GObject.SignalFlags.RUN_FIRST, None, (int,)),
    }

    _time_label:     Gtk.Label = Gtk.Template.Child("time_label")
    _pace_label:     Gtk.Label = Gtk.Template.Child("pace_label")
    _on_slide_label: Gtk.Label = Gtk.Template.Child("on_slide_label")

    def __init__(self) -> None:
        super().__init__()
        self._slide_info: list[dict] = []
        #: The slide on screen.
        self.slide = 0
        #: How long the talk should take, in seconds; 0 counts up only.
        self.target_secs = 0
        # The clock, read rather than counted (talk_clock.py), and where it
        # stood when the current slide came up.
        self._clock       = TalkClock()
        self._slide_began = 0.0
        self._last_second = -1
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
        """Back to zero."""
        self._clock.reset()
        self._slide_began = 0.0
        self._last_second = -1
        self._show_time()

    def _tick(self) -> bool:
        self._show_time()
        return GLib.SOURCE_CONTINUE

    def _show_time(self) -> None:
        """Put the clock and the pace on screen."""
        elapsed = self.elapsed

        if self.target_secs > 0:
            # Counting down, and past zero when the talk overruns.
            remaining = self.target_secs - elapsed
            sign = "-" if remaining < 0 else ""
            self._time_label.set_text(sign + _hhmmss(abs(remaining)))
            # Warn at 5 min remaining, alert when overrun
            warn_secs  = self.target_secs - 5 * 60
            alert_secs = self.target_secs
        else:
            # Counting up, with fixed thresholds.
            self._time_label.set_text(_hhmmss(elapsed))
            warn_secs  = 25 * 60
            alert_secs = 35 * 60

        self._time_label.remove_css_class("warning")
        self._time_label.remove_css_class("error")
        if elapsed >= alert_secs:
            self._time_label.add_css_class("error")
        elif elapsed >= warn_secs:
            self._time_label.add_css_class("warning")

        on_slide = self._clock.elapsed() - self._slide_began
        self._on_slide_label.set_text(f"{_mmss(on_slide)} on this slide")
        self._update_pace()
        self.emit("shown")

        # Once a second, not once a tick.
        if elapsed != self._last_second:
            self._last_second = elapsed
            self.emit("second", elapsed)

    # ── The slides ────────────────────────────────────────────────────────────

    def move_to(self, slide: int) -> None:
        """
        Slide *slide* came up.

        A new slide starts its own count; a step of the same one does not.
        """
        if slide != self.slide:
            self._bank_slide_time()
        self.slide = slide
        self._update_pace()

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
        said = (f"{_mmss(secs)} of script" if scripted
                else f"{_mmss(secs)} estimated")
        # Beside the estimate, not instead of it: the script says what the
        # slide should take, the rehearsal what it did.
        rehearsed = self._rehearsed[i]
        if rehearsed is not None:
            said += f" · {format_seconds(rehearsed)} rehearsed"
        return said

    # ── Pace ──────────────────────────────────────────────────────────────────

    def _update_pace(self) -> None:
        """
        Say whether the clock and the script agree about where you are.

        Compared against a window rather than a point: a slide is due to
        run from one second to another, and anywhere inside that is on
        pace.  Being told you are four seconds adrift is noise.
        """
        self._pace_label.remove_css_class("ahead")
        self._pace_label.remove_css_class("behind")

        if not self._schedule or self._schedule[-1] <= 0:
            self._pace_label.set_text("")     # nothing to be measured against
            return

        i         = self.slide
        due_end   = self._schedule[i]
        due_start = self._schedule[i - 1] if i > 0 else 0

        if self.elapsed < due_start:
            said = f"{_mmss(due_start - self.elapsed)} ahead"
            self._pace_label.add_css_class("ahead")
        elif self.elapsed > due_end:
            said = f"{_mmss(self.elapsed - due_end)} behind"
            self._pace_label.add_css_class("behind")
        else:
            said = "on pace"
        against = self._against_rehearsal()
        self._pace_label.set_text(f"{said} · {against}" if against else said)

    def _against_rehearsal(self) -> str:
        """
        Where the clock stands against the last rehearsal, if it reached here.

        Only when every slide up to this one was rehearsed: a cumulative
        time with a hole in it is not a time the speaker ever took.  Inside
        the window this slide took last time counts as level.
        """
        i = self.slide
        reached = self._rehearsed[:i + 1]
        upto = [t for t in reached if t is not None]
        if not upto or len(upto) != len(reached):
            return ""
        end = sum(upto)
        start = end - upto[-1]
        if self.elapsed < start:
            return f"{_mmss(start - self.elapsed)} ahead of rehearsal"
        if self.elapsed > end:
            return f"{_mmss(self.elapsed - end)} behind rehearsal"
        return "as rehearsed"
