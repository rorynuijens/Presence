"""
How long a talk has been running, read off a clock rather than counted.

The presenter's timer used to add one to a counter every time a one-second
GLib timeout fired.  A timeout is a request, not a promise: the main loop
runs it when it gets round to it, GLib coalesces ``timeout_add_seconds`` to
save power, and a busy frame or a suspended laptop delays it further.  Every
late callback was a second lost, so the clock ran slow by however long the
talk had been held up — and that is the number the speaker paces against.

A ``TalkClock`` stores when it was started and how much time it had banked
before its last pause, and works the elapsed time out from a monotonic clock
whenever it is asked.  How often anyone asks no longer matters.

No GTK here, so the tests can hand it a clock of their own.
"""

from __future__ import annotations

import time
from typing import Callable


class TalkClock:
    """Elapsed time for a talk, with pause and reset."""

    def __init__(self, now: Callable[[], float] = time.monotonic) -> None:
        self._now = now
        self._banked = 0.0                 # seconds run before the last start
        self._started: float | None = None  # when it last started, if running

    @property
    def running(self) -> bool:
        return self._started is not None

    def start(self) -> None:
        """Start, or carry on after a pause.  Starting a running clock is a no-op."""
        if self._started is None:
            self._started = self._now()

    def pause(self) -> None:
        """Stop counting, keeping what has run so far."""
        if self._started is not None:
            self._banked += self._now() - self._started
            self._started = None

    def toggle(self) -> bool:
        """Pause a running clock or resume a paused one; True when now running."""
        if self.running:
            self.pause()
        else:
            self.start()
        return self.running

    def reset(self) -> None:
        """Back to zero.  A running clock keeps running from there."""
        self.seek(0.0)

    def seek(self, seconds: float) -> None:
        """Set the elapsed time to *seconds*, running or not."""
        self._banked = max(0.0, float(seconds))
        if self._started is not None:
            self._started = self._now()

    def elapsed(self) -> float:
        """Seconds of talk so far, pauses left out."""
        if self._started is None:
            return self._banked
        return self._banked + (self._now() - self._started)
