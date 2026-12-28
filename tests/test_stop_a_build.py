"""
test_stop_a_build.py — The chip stops a build, and says what a slow one does.

It used to be greyed out while building (I37), and "Building…" looked the same
for a second and for a minute (I38).
"""

import time

import pytest

pytest.importorskip("gi")

from tests.test_build_coordinator import coordinator
from tests.test_build_queue import _busy, _setup
from tests.test_strangers_decks import FINE, LONG_WORD


def test_clicking_the_chip_stops_a_build_and_else_starts_one(tmp_path):
    coord, win = _setup(tmp_path)
    stopped = []
    win.converter.stop = lambda: stopped.append(True)
    coord.chip_clicked()
    assert coord.converting and stopped == []
    coord.chip_clicked()
    assert stopped == [True]


def test_what_waited_for_a_stopped_build_is_let_go_in_silence(tmp_path):
    coord, win = _setup(tmp_path)
    ran, (calls, on_wait) = [], _busy()
    coord.with_current_build(lambda: ran.append(True), on_wait=on_wait)
    coord.on_stopped(win.converter)

    assert ran == [] and calls == [True, False]
    assert not coord.converting and win.present_button.sensitive
    assert win.messages.said is None
    assert coord.state() == "stale"
    # The same words can be built again after that.
    win.converter.running = False
    coord.build_if_needed()
    assert coord.converting


@pytest.mark.parametrize("busy_with, said", [
    (None, "Building…"),
    (("slide", 11), "Drawing slide 12…"),
    (("web", "pictures.example"), "Waiting for pictures.example…"),
])
def test_a_long_build_says_what_it_is_busy_with(busy_with, said):
    coord, win = coordinator(current="a", built="a", converting=True)
    coord.update_chip()
    win.converter.busy_with = busy_with
    coord._say_what_is_slow()

    assert win.chip_label.get_label() == said
    assert (win.chip.child, win.chip.icon) == ("icon", "media-playback-stop-symbolic")
    assert win.chip.tooltip == f"{said}\nStop building"
    assert win.chip.a11y == f"{said} — stop"
    coord.update_chip()                 # typing goes on meanwhile
    assert win.chip_label.get_label() == said

    coord.converting = False
    coord._quick()
    coord.update_chip()
    assert win.chip_label.get_label() == "Up to date"


def test_a_real_build_stops_at_once_and_the_next_one_runs(tmp_path):
    pytest.importorskip("weasyprint")
    from gi.repository import GLib
    from presence.converter import Converter
    converter, said = Converter(), []
    for name in ("conversion-stopped", "conversion-failed", "conversion-complete"):
        converter.connect(name, lambda *_, name=name: said.append(name))

    def until(true, seconds=30) -> None:
        ends = time.monotonic() + seconds
        while not true() and time.monotonic() < ends:
            GLib.MainContext.default().iteration(False)
            time.sleep(0.005)

    converter.convert(f"{FINE}{LONG_WORD}\n", tmp_path, tmp_path / "talk.pdf")
    until(lambda: converter.busy_with == ("slide", 1))
    converter.convert("# Waiting", tmp_path, tmp_path / "talk.pdf")
    began = time.monotonic()
    converter.stop()
    until(lambda: said)
    assert said == ["conversion-stopped"] and time.monotonic() - began < 2
    assert not (tmp_path / "talk.pdf").exists()

    converter.convert("# Fine", tmp_path, tmp_path / "talk.pdf")
    until(lambda: len(said) > 1)
    assert said == ["conversion-stopped", "conversion-complete"]
    converter.shut_down()
