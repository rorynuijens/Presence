"""
worker.py — Work that can be stopped, in a Python of its own.

Laying out a deck can take for ever: an SVG of two kilobytes can draw a
million copies of itself (decision 0033).  A thread cannot be stopped from
outside, so WeasyPrint and Poppler run in a process, which can.  It also gives
back all its memory when it ends, whatever was left behind in it.

:class:`Worker` is that process, seen from here.  It is given functions of
this package to call, and what they return comes back.  While one works it
says how far it is with :func:`report`, and one that has nothing to say for too
long is ended.

It is this same Python, inside the Flatpak as much as outside it, and nothing
else is ever started (decision 0009).  It is no sandbox: what a deck may read
is for ``sources.py`` to say.  No GTK.
"""
from __future__ import annotations

import logging
import logging.handlers
import os
import pickle
import signal
import subprocess
import sys
import threading
import time
import traceback
from collections.abc import Callable
from multiprocessing.connection import Connection, Pipe
from typing import Any

log = logging.getLogger(__name__)

#: Told what the work has got to: a kind of thing, and which.
Told = Callable[[str, Any], None]


class Stopped(Exception):
    """Somebody stopped the work."""


class TookTooLong(Exception):
    """The work was ended, because it got no further."""


# ── In the process that does the work ─────────────────────────────────────────

_tell: Told | None = None


def report(kind: str, which: object) -> None:
    """Say what is being worked on now.  Goes nowhere outside a worker."""
    if _tell is not None:
        _tell(kind, which)


class _LogSender(logging.handlers.QueueHandler):
    """Has what is logged here logged by whoever asked for the work."""

    def __init__(self, send: Callable[..., None]) -> None:
        super().__init__(None)          # type: ignore[arg-type]
        self._send = send

    def enqueue(self, record: logging.LogRecord) -> None:
        self._send("log", record)


def main() -> None:
    """Do what is asked over the connection given, until it closes."""
    global _tell
    # Ctrl+C in a terminal goes to every process.  The one that asked decides.
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    threading.Thread(target=_end_with_parent, daemon=True).start()
    connection = Connection(int(sys.argv[1]))
    sending = threading.Lock()

    def send(*message: object) -> None:
        with sending:
            connection.send(message)

    root = logging.getLogger()
    root.setLevel(int(sys.argv[2]))
    root.addHandler(_LogSender(send))
    _tell = send
    while True:
        try:
            func, args = connection.recv()
        except EOFError:
            return
        try:
            answer = "done", func(*args)
        except Exception as exc:
            answer = "failed", _sendable(exc)
        send(*answer)
        del func, args, answer          # not kept until the next request


def _end_with_parent() -> None:
    """End when the one who asked does, however busy the work is."""
    while os.read(0, 1):
        pass
    os._exit(0)


def _sendable(exc: Exception) -> Exception:
    """*exc* with where it came from, as something that can be sent."""
    exc.add_note(traceback.format_exc())
    try:
        pickle.loads(pickle.dumps(exc))
        return exc
    except Exception:
        return RuntimeError(f"{type(exc).__name__}: {exc}")


# ── Where the work is asked for ───────────────────────────────────────────────

class Worker:
    """
    A process that works for one caller at a time.

    It starts with the first call and stays for the next.  :meth:`stop` can be
    called from any thread, and is for good.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._process: subprocess.Popen | None = None
        self._connection: Connection | None = None
        self._stopped = False

    def call(self, func: Callable, *args: object, stall: float,
             in_all: float | None = None, told: Told | None = None) -> Any:
        """
        What *func* returns for *args*, or raises.

        :class:`TookTooLong` when it reports nothing for *stall* seconds, or
        is not done after *in_all*, and :class:`Stopped` when it was stopped.
        *told* gets what it reports.
        """
        try:
            return self._ask(func, args, stall, in_all, told)
        except (EOFError, ConnectionError):
            raise self._why_it_ended() from None

    def _ask(self, func, args, stall, in_all, told) -> Any:
        connection = self._started()
        ends = time.monotonic() + in_all if in_all else None
        answered = False
        try:
            connection.send((func, args))
            while True:
                wait = stall if ends is None else min(
                    stall, max(0.0, ends - time.monotonic()))
                if not connection.poll(wait):
                    raise TookTooLong(f"No further after {wait:.0f} seconds")
                kind, *what = connection.recv()
                if kind == "log":
                    logger = logging.getLogger(what[0].name)
                    if logger.isEnabledFor(what[0].levelno):
                        logger.handle(what[0])
                elif kind in ("done", "failed"):
                    answered = True
                    break
                else:
                    if told is not None:
                        told(kind, what[0])
                    if ends is not None and time.monotonic() >= ends:
                        raise TookTooLong("Not done in time")
        finally:
            if not answered:
                self._end()             # it may still be working
        if kind == "failed":
            raise what[0]
        return what[0]

    def _started(self) -> Connection:
        """The connection to the process, which is started if there is none."""
        with self._lock:
            if self._stopped:
                raise Stopped
            if self._connection is None or self._process is None or (
                    self._process.poll() is not None):
                # WeasyPrint's notes are only for who asks to see them, as it
                # sees to itself where it is imported.
                quiet = logging.getLogger("weasyprint")
                if not quiet.handlers:
                    quiet.addHandler(logging.NullHandler())
                    quiet.setLevel(logging.WARNING)
                ours, theirs = Pipe()
                # The same places to import from, and never the folder the
                # deck happens to be in.
                path = [entry for entry in sys.path if entry]
                self._process = subprocess.Popen(
                    [sys.executable, "-c",
                     f"import sys; sys.path[:] = {path!r}; "
                     f"from {__name__} import main; main()",
                     str(theirs.fileno()),
                     str(logging.getLogger("presence").getEffectiveLevel())],
                    stdin=subprocess.PIPE, pass_fds=(theirs.fileno(),))
                theirs.close()
                self._connection = ours
            return self._connection

    def stop(self) -> None:
        """End it, whatever it is doing.  What waits for it gets Stopped."""
        self._stopped = True
        self._end()

    def _end(self) -> None:
        with self._lock:
            process = self._process
            if process is not None:
                process.kill()
                process.wait()
                if process.stdin is not None:
                    process.stdin.close()

    def _why_it_ended(self) -> Exception:
        if self._stopped:
            return Stopped()
        code = self._process.wait() if self._process is not None else 0
        # Nobody here killed it, so the system did, and that is why it does.
        if code == -signal.SIGKILL:
            return MemoryError()
        return RuntimeError(f"the process drawing the slides ended ({code})")

    def __enter__(self) -> Worker:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.stop()
