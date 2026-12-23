"""
test_monitor_cleanup.py — What a presenter and its audience screen leave
behind when a monitor comes or goes, and when they close.

The crash that monitor hotplug used to cause is gone: neither window re-seats
itself when the set of outputs changes (see ``_on_monitors_changed``).  What
was left was housekeeping.

* The audience screen listens for ``GdkMonitor::invalidate`` on every monitor
  it has seen, and never stopped.  Monitors live as long as the display, and a
  handler on one holds the window through its closure, so a slideshow that had
  been closed stayed alive for as long as the screen it was shown on.
* The presenter queues a repaint of its monitor icon each time the list
  changes, and that callback did not look at whether the window was closing.
"""

import pytest

gi = pytest.importorskip("gi")
from gi.repository import GLib  # noqa: E402

# The fixtures and stand-ins the presenter tests are built on.
from test_presenter import presenter, slideshow  # noqa: E402,F401


class FakeMonitor:
    """A GdkMonitor as far as the audience screen listens to one."""

    def __init__(self) -> None:
        self.handlers = {}
        self._next = 1

    def connect(self, signal, callback):
        handler, self._next = self._next, self._next + 1
        self.handlers[handler] = (signal, callback)
        return handler

    def disconnect(self, handler):
        del self.handlers[handler]

    def get_connector(self):
        return "FAKE-1"


class FakeMonitorList:
    def __init__(self, *monitors) -> None:
        self.monitors = list(monitors)

    def get_n_items(self):
        return len(self.monitors)

    def get_item(self, index):
        return self.monitors[index] if 0 <= index < len(self.monitors) else None


def _let_idles_run() -> None:
    ctx = GLib.MainContext.default()
    while ctx.pending():
        ctx.iteration(False)


# ── The audience screen lets go of monitors ───────────────────────────────────

def test_a_monitor_that_arrives_is_listened_to(slideshow):
    win = slideshow()
    plugged = FakeMonitor()
    model = FakeMonitorList(plugged)

    win.placement._on_monitors_changed(model, 0, 0, 1)

    assert [signal for signal, _cb in plugged.handlers.values()] == ["invalidate"]


def test_closing_lets_go_of_every_monitor_it_listened_to(slideshow):
    win = slideshow()
    first, second = FakeMonitor(), FakeMonitor()
    model = FakeMonitorList(first, second)
    win.placement._on_monitors_changed(model, 0, 0, 2)
    assert first.handlers and second.handlers

    win.close_by_presenter()

    assert not first.handlers
    assert not second.handlers


def test_a_monitor_that_has_gone_is_forgotten_not_disconnected_twice(slideshow):
    win = slideshow()
    gone, staying = FakeMonitor(), FakeMonitor()
    win.placement._on_monitors_changed(FakeMonitorList(gone, staying), 0, 0, 2)

    win.placement._on_monitor_invalidate(gone)
    win.close_by_presenter()            # must not trip over the one that went

    assert not staying.handlers


def test_the_real_monitors_are_let_go_too(slideshow):
    # Whatever outputs this display has: the handlers connected in the
    # constructor, on the real thing, are gone after closing.
    from gi.repository import GObject
    win = slideshow()
    held = list(win.placement._monitor_handlers)
    assert held, "the screen should be listening to the display's monitors"
    assert all(GObject.signal_handler_is_connected(m, h) for m, h in held)

    win.close_by_presenter()

    assert not any(GObject.signal_handler_is_connected(m, h) for m, h in held)
    assert win.placement._monitor_handlers == []


# ── The presenter leaves a closing window alone ───────────────────────────────

class IconSpy:
    def __init__(self) -> None:
        self.touched = 0

    def set_from_icon_name(self, name):   self.touched += 1
    def set_tooltip_text(self, text):     self.touched += 1


def test_a_repaint_queued_before_closing_does_not_run_after_it(presenter):
    win = presenter()
    win._monitor_icon = spy = IconSpy()
    GLib.idle_add(win._update_monitor_indicator)    # queued while still open

    win.do_close_request()
    _let_idles_run()

    assert spy.touched == 0


def test_a_monitor_change_while_closing_queues_nothing(presenter):
    win = presenter()
    win._monitor_icon = spy = IconSpy()
    win.do_close_request()

    win._on_monitors_changed(None, 0, 0, 1)
    _let_idles_run()

    assert spy.touched == 0


def test_an_open_presenter_still_follows_the_monitors(presenter):
    win = presenter()
    win._monitor_icon = spy = IconSpy()

    win._on_monitors_changed(None, 0, 0, 1)
    _let_idles_run()

    assert spy.touched > 0
