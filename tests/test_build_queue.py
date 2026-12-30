"""
test_build_queue.py — Export and Present wait for the build that has the edit.

Asking for a build while one is running does not stop the running one: the
converter queues the new request and starts it as soon as the first ends.
Export and Present used to run as soon as *any* build landed — the running
one, made from the text before the edit — so pressing Export a moment after
typing could ship the previous deck.  They now wait for the newest build
asked for, and their busy buttons stay busy until it lands.
"""

from pathlib import Path

from presence.build_coordinator import BuildCoordinator
from tests.test_build_coordinator import FakeWindow, SettledConverter


class _Converter(SettledConverter):
    """Queues like the real one: one build at a time, the newest waiting."""

    def __init__(self):
        self.running = False
        self.building_text = self.building_for = None
        self.queued = None
        self.slide_info, self.thumbnails, self.problems = [], [], []
        self.stage_pdf = None
        self.ratio = "16:9"

    def convert(self, text, base_dir, output_path, asked_for=None, replace=False):
        if self.running:
            self.queued = (text, asked_for)
            return
        self.running = True
        self.building_text, self.building_for = text, asked_for
        self.coord.on_started(self)

    def stop(self):
        """Asked to; as here, it may have finished just before."""
        self.queued = None

    def finish(self, ok=True):
        """End the running build, then start the queued one like _on_success."""
        self.running = False
        if ok:
            self.coord.on_complete(self, 0, 0.0, "/tmp/out.pdf", "file:///o.html")
        else:
            self.coord.on_failed(self, "boom")
        if self.queued is not None:
            (text, asked_for), self.queued = self.queued, None
            self.convert(text, None, Path("/tmp/out.pdf"), asked_for)


class _Sidebar:
    def set_converting(self, on): pass
    def update_from_conversion(self, *a, **kw): return 0
    def update_from_deck(self, deck): pass


def _setup(tmp_path):
    win = FakeWindow("first")
    win.sidebar = _Sidebar()
    win.converter = _Converter()
    win.documents.file_path = tmp_path / "talk.md"
    coord = BuildCoordinator(win)
    win.converter.coord = coord
    return coord, win


def _busy():
    calls = []
    return calls, calls.append


def test_export_during_a_build_waits_for_the_build_with_the_edit(tmp_path):
    coord, win = _setup(tmp_path)
    coord.trigger()                              # building "first"
    win.editor._text = "first, edited"
    shipped = []
    calls, on_wait = _busy()

    coord.with_current_build(lambda: shipped.append(coord.built_text),
                             on_wait=on_wait)
    win.converter.finish()                       # the old build lands

    assert shipped == []                         # it must not ship "first"
    assert calls == [True]                       # and the button stays busy

    win.converter.finish()                       # the queued build lands

    assert shipped == ["first, edited"]
    assert calls == [True, False]


def test_the_built_text_is_what_was_built_not_what_is_on_screen(tmp_path):
    """Typing on while a queued build runs must not count as built."""
    coord, win = _setup(tmp_path)
    coord.trigger()
    win.editor._text = "second"
    coord.trigger()                              # queued
    win.editor._text = "third"                   # typed before it starts
    win.converter.finish()                       # "second" starts now

    win.converter.finish()

    assert coord.built_text == "second"
    assert coord.state() == "stale"


def test_a_failed_old_build_does_not_drop_what_waits_for_the_new_one(tmp_path):
    coord, win = _setup(tmp_path)
    coord.trigger()
    win.editor._text = "edited"
    shipped = []
    calls, on_wait = _busy()
    coord.with_current_build(lambda: shipped.append(True), on_wait=on_wait)

    win.converter.finish(ok=False)               # the old build fails
    assert shipped == [] and calls == [True]

    win.converter.finish()                       # the new one lands
    assert shipped == [True] and calls == [True, False]


def test_a_failed_newest_build_still_drops_the_action(tmp_path):
    coord, win = _setup(tmp_path)
    win.editor._text = "edited"
    shipped = []
    calls, on_wait = _busy()
    coord.with_current_build(lambda: shipped.append(True), on_wait=on_wait)

    win.converter.finish(ok=False)

    assert shipped == []
    assert calls == [True, False]
    assert coord._after_build == []


def test_an_idle_converter_runs_the_action_on_the_one_build(tmp_path):
    coord, win = _setup(tmp_path)
    shipped = []
    coord.with_current_build(lambda: shipped.append(coord.built_text))

    win.converter.finish()

    assert shipped == ["first"]
