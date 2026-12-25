"""
test_cli_watch.py — ``presence-cli --watch`` follows every save (1.12, I3).

The build is replaced by one that notes what the deck said, so this is about
noticing saves, not about making PDFs.
"""

import argparse
import os
import sys
import threading
import time

import pytest

from presence.slides import cli
from presence.slides.files import write_file


@pytest.fixture(params=["events", "polling"])
def watched(request, tmp_path, monkeypatch):
    """A deck being watched, and the list of texts that were built."""
    if request.param == "events":
        pytest.importorskip("watchdog")
    else:
        monkeypatch.setitem(sys.modules, "watchdog", None)
        monkeypatch.setitem(sys.modules, "watchdog.events", None)
        monkeypatch.setattr(cli, "_POLL_SECONDS", 0.05)
    monkeypatch.setattr(cli, "_QUIET_SECONDS", 0.1)
    deck = tmp_path / "talk.md"
    deck.write_text("first")
    built, stop = [], threading.Event()

    def build(source, *_args, **_kw):
        if stop.is_set():
            raise KeyboardInterrupt
        built.append(source.read_text())
        time.sleep(build.takes)
    build.takes = 0

    monkeypatch.setattr(cli, "convert", build)
    args = argparse.Namespace(input=deck, output=tmp_path / "talk.pdf", theme=None,
                              ratio=None, logo=None, thumbnails=False,
                              remote_images=False)
    thread = threading.Thread(target=cli._watch, args=(args, None), daemon=True)
    thread.start()
    wait_for(lambda: built == ["first"])
    yield deck, built, build
    stop.set()
    deck.write_text("stop, please")
    thread.join(5)
    assert not thread.is_alive()


def wait_for(true, seconds=5):
    until = time.monotonic() + seconds
    while not true() and time.monotonic() < until:
        time.sleep(0.01)
    assert true()


def test_a_file_written_in_place(watched):
    deck, built, _build = watched
    deck.write_text("second")
    wait_for(lambda: built[-1] == "second")


def test_a_file_that_is_replaced(watched):
    deck, built, _build = watched
    write_file(deck, "from Presence")           # how Presence saves
    wait_for(lambda: built[-1] == "from Presence")
    other = deck.with_name("4913")
    other.write_text("from another editor")
    os.replace(other, deck)
    wait_for(lambda: built[-1] == "from another editor")


def test_a_file_that_is_away_for_a_moment(watched):
    deck, built, _build = watched
    deck.unlink()
    time.sleep(0.3)
    deck.write_text("back again")
    wait_for(lambda: built[-1] == "back again")


def test_the_last_of_quick_saves_is_built(watched):
    deck, built, build = watched
    build.takes = 0.3
    for text in ("a", "bb", "ccc"):
        deck.write_text(text)
        time.sleep(0.15)
    wait_for(lambda: built[-1] == "ccc")


def test_other_files_do_not_build(watched):
    deck, built, _build = watched
    deck.with_suffix(".pdf").write_text("the result itself")
    time.sleep(0.5)
    assert built == ["first"]
