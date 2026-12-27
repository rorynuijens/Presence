"""
handlers.py — Being called back, without staying in memory for it.

A widget's handler holds whoever it calls, and that one holds the widget.
Python cannot see GTK's half of such a loop, so a closed window used to stay
until the app ended.  The handlers made here do not keep their owner alive.
"""

from __future__ import annotations

import weakref
from typing import Any
from collections.abc import Callable

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import GLib, GObject


def loosely(thing: Any) -> Callable[[], Any]:
    """
    What answers *thing* for as long as something else holds it, then None.

    A widget has to be asked for GObject's own weak reference.  Python's
    follows the wrapper around it, and PyGObject may drop that and make
    another while the widget is still on screen.
    """
    if thing is None:
        return lambda: None
    if isinstance(thing, GObject.Object):
        return thing.weak_ref()
    return weakref.ref(thing)


class Weakly:
    """
    A bound method that does not hold what it is bound to.

    Once its owner is gone, calling it does nothing.  It equals the method, so
    ``handler_block_by_func()`` finds it by the method's own name.
    """

    def __init__(self, method: Callable, *args) -> None:
        self._owner = loosely(method.__self__)
        # GTK's own methods have no function to take, only a name.
        self._function = getattr(method, "__func__", None)
        self._name = method.__name__
        self._args = args

    def _method(self) -> Callable | None:
        owner = self._owner()
        if owner is None:
            return None
        if self._function is None:
            return getattr(owner, self._name)
        return self._function.__get__(owner)

    def __call__(self, *args) -> Any:
        method = self._method()
        return None if method is None else method(*self._args, *args)

    def __eq__(self, other: object) -> bool:
        method = self._method()
        return method is not None and method == other

    __hash__ = object.__hash__


class _Call(Weakly):
    """The same, called with its own arguments and not the signal's."""

    def __call__(self, *_said) -> Any:
        return super().__call__()


def connect(source: GObject.Object, signal: str, method: Callable,
            *args) -> int:
    """
    Call *method* with what *signal* says, and then *args*.

    *args* are held as long as the handler is, so none of them may be, or
    belong to, the window *source* is in.
    """
    return source.connect(signal, Weakly(method), *args)


def connect_call(source: GObject.Object, signal: str, method: Callable,
                 *args) -> int:
    """Call *method* with *args* alone, whatever *signal* says."""
    return source.connect(signal, _Call(method, *args))


class Delayed:
    """One call, made once nobody has asked for it again for a while."""

    def __init__(self, delay_ms: int, callback: Callable[[], object]) -> None:
        self._delay_ms = delay_ms
        self._callback = callback
        self._source: int | None = None

    @property
    def waiting(self) -> bool:
        return self._source is not None

    def start(self) -> None:
        """Make the call after the delay, counted from now."""
        self.cancel()
        self._source = GLib.timeout_add(self._delay_ms, self._fire)

    def cancel(self) -> None:
        if self._source is not None:
            GLib.source_remove(self._source)
            self._source = None

    def _fire(self) -> bool:
        self._source = None
        self._callback()
        return GLib.SOURCE_REMOVE
