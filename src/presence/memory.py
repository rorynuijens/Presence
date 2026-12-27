"""
memory.py — giving a finished build's memory back to the system.

Laying out a deck makes a few hundred megabytes of short-lived objects.  All
of it is freed, but WeasyPrint's box tree refers to itself, so it waits for
Python's cycle collector, and glibc then keeps the freed pages for reuse.
Rebuilding one deck forty times left Presence at about 530 MB resident, of
which about 280 MB was in use.
"""
from __future__ import annotations

import ctypes
import gc


def _find_malloc_trim():
    """glibc's ``malloc_trim``, or None under a C library without one."""
    try:
        trim = ctypes.CDLL(None).malloc_trim
    except (OSError, AttributeError, TypeError):
        return None
    trim.argtypes = [ctypes.c_size_t]
    trim.restype  = ctypes.c_int
    return trim


_malloc_trim = _find_malloc_trim()


def release_unused() -> None:
    """
    Collect dead objects and return the freed pages to the system.

    Call it once nothing refers to what is to go; before that there is little
    to give back.  After a build that is on its worker thread, because it
    takes a moment.  After widgets it has to be on the main thread.
    """
    gc.collect()
    if _malloc_trim is not None:
        _malloc_trim(0)
