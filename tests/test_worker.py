"""
test_worker.py — Work in a process of its own, which can be ended.

A thread cannot be stopped, so a deck that takes for ever kept one of the
processor's cores busy until Presence was quit (#68).
"""

import logging
import os
import signal
import threading
import time

import pytest

from presence.slides import worker
from presence.slides.worker import Stopped, TookTooLong, Worker


# ── What the worker is asked to do.  It imports these from here. ──────────────

def hang() -> None:
    while True:
        pass


def step(times: int, pause: float) -> str:
    for number in range(times):
        worker.report("page", number)
        time.sleep(pause)
    return "done"


def refuse() -> None:
    raise PermissionError(13, "Permission denied", "talk.pdf")


class Odd(Exception):
    def __init__(self, one, two) -> None:
        super().__init__("cannot be sent")


def refuse_oddly() -> None:
    raise Odd(1, 2)


def warn() -> None:
    logging.getLogger("presence.slides.x").warning("Not loading %s", "a.png")


def die(how: int) -> None:
    os.kill(os.getpid(), how)


def _is_gone(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


def _until(true, seconds=10) -> bool:
    ends = time.monotonic() + seconds
    while not true() and time.monotonic() < ends:
        time.sleep(0.01)
    return true()


# ── ──────────────────────────────────────────────────────────────────────────

def test_it_works_elsewhere_and_stays_for_the_next_call():
    with Worker() as made:
        first = made.call(os.getpid, stall=30)
        assert first != os.getpid()
        assert made.call(os.getpid, stall=30) == first
    assert _is_gone(first)


def test_what_gets_no_further_is_ended_and_the_next_call_starts_afresh():
    with Worker() as made:
        first = made.call(os.getpid, stall=30)
        with pytest.raises(TookTooLong):
            made.call(hang, stall=0.3)
        assert _is_gone(first)
        assert made.call(os.getpid, stall=30) != first


def test_what_keeps_moving_on_may_take_longer_than_the_limit():
    heard = []
    with Worker() as made:
        made.call(os.getpid, stall=30)
        assert made.call(step, 8, 0.1, stall=0.6,
                         told=lambda *said: heard.append(said)) == "done"
        assert heard == [("page", n) for n in range(8)]
        with pytest.raises(TookTooLong):
            made.call(step, 10_000, 0.01, stall=5, in_all=0.5)


def test_it_can_be_stopped_from_another_thread():
    made, began = Worker(), time.monotonic()
    threading.Timer(0.5, made.stop).start()
    with pytest.raises(Stopped):
        made.call(hang, stall=60)
    assert time.monotonic() - began < 10
    with pytest.raises(Stopped):        # and for good
        made.call(os.getpid, stall=30)


def test_an_error_comes_back_as_it_was():
    with Worker() as made:
        with pytest.raises(PermissionError) as caught:
            made.call(refuse, stall=30)
        assert caught.value.filename == "talk.pdf"
        with pytest.raises(RuntimeError, match="Odd: cannot be sent"):
            made.call(refuse_oddly, stall=30)


def test_what_it_logs_is_logged_here(caplog):
    with Worker() as made:
        made.call(warn, stall=30)
    assert "Not loading a.png" in caplog.messages


def test_one_the_system_ends_ran_out_of_memory():
    with Worker() as made:
        with pytest.raises(MemoryError):
            made.call(die, signal.SIGKILL, stall=30)
        with pytest.raises(RuntimeError, match="ended"):
            made.call(die, signal.SIGSEGV, stall=30)


def test_it_does_not_outlive_the_one_who_asked():
    """Not even in the middle of something, when nobody could say goodbye."""
    made = Worker()
    pid = made.call(os.getpid, stall=30)
    threading.Thread(target=lambda: pytest.raises(
        Exception, made.call, hang, stall=60), daemon=True).start()
    time.sleep(0.3)
    made._process.stdin.close()         # what the end of a process does
    assert _until(lambda: made._process.poll() is not None)
    assert _is_gone(pid)


def test_a_deck_folder_is_no_place_to_import_from(tmp_path, monkeypatch):
    (tmp_path / "pickle.py").write_text("raise SystemExit('taken over')")
    monkeypatch.chdir(tmp_path)
    monkeypatch.syspath_prepend("")
    with Worker() as made:
        assert made.call(len, "four", stall=30) == 4
