"""
test_talk_clock.py — the talk's clock is read, not counted.

The presenter used to add a second each time a one-second timeout fired, so
every late callback was a second lost.  These hand the clock a fake time
source and fire it at arbitrary moments: the answer depends on the time, never
on how often it was asked.
"""
from presence.talk_clock import TalkClock


class FakeTime:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_late_callbacks_lose_nothing():
    t = FakeTime()
    clock = TalkClock(now=t)
    clock.start()
    # A main loop held up for 4.7 seconds asks once, not five times.
    t.now += 4.75
    assert clock.elapsed() == 4.75
    t.now += 600
    assert int(clock.elapsed()) == 604


def test_pause_holds_the_time_and_resume_carries_on():
    t = FakeTime()
    clock = TalkClock(now=t)
    clock.start()
    t.now += 30
    clock.pause()
    t.now += 120                     # a question from the floor
    assert clock.elapsed() == 30
    assert not clock.running
    clock.toggle()
    t.now += 5
    assert clock.elapsed() == 35


def test_reset_keeps_a_running_clock_running():
    t = FakeTime()
    clock = TalkClock(now=t)
    clock.start()
    t.now += 50
    clock.reset()
    assert clock.elapsed() == 0
    t.now += 3
    assert clock.elapsed() == 3


def test_reset_keeps_a_paused_clock_paused():
    t = FakeTime()
    clock = TalkClock(now=t)
    clock.start()
    t.now += 50
    clock.pause()
    clock.reset()
    t.now += 10
    assert clock.elapsed() == 0


def test_starting_twice_does_not_restart():
    t = FakeTime()
    clock = TalkClock(now=t)
    clock.start()
    t.now += 10
    clock.start()
    assert clock.elapsed() == 10


def test_seek_sets_the_time():
    t = FakeTime()
    clock = TalkClock(now=t)
    clock.seek(90)
    assert clock.elapsed() == 90
    clock.seek(-5)
    assert clock.elapsed() == 0
