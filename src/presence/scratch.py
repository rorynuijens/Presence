"""
scratch.py — Folders that last as long as the window using them.

An open bundle is unpacked in one, and a window's builds are written in
another.  Both hold the writer's own work, so neither may stay behind.  The
window removes them when it closes; one that crashed could not, so the next
Presence to start does it.

It has to know that nobody is using them.  Each folder is locked for as long as
its window has it, and the system lets go of a lock when a program ends,
however it ends.  A process number would not do: inside Flatpak every
Presence has the same few.
"""

from __future__ import annotations

import fcntl
import logging
import os
import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path

import gi
gi.require_version("GLib", "2.0")
from gi.repository import GLib

log = logging.getLogger(__name__)

#: Not the ``presence-`` and ``build-`` of before 1.20.  Those were not locked,
#: so an older Presence may still be using one.
_PREFIX = "presence-open-"

# The locks this process holds, as open files.
_held: dict[Path, int] = {}


def bundles_folder() -> Path:
    """
    Where bundles are unpacked.

    On the disk, for one may hold 2 GB, and beside the builds rather than among
    them, because a crash may leave unsaved work in here (pres_folder.py).
    """
    return cache_folder() / "bundles"


def temp_folder() -> Path:
    """Where they were unpacked before 1.31: often in memory."""
    return Path("/tmp" if os.environ.get("FLATPAK_ID") else tempfile.gettempdir())


def cache_folder() -> Path:
    """Where builds are written."""
    return Path(GLib.get_user_cache_dir()) / "presence"


def make(parent: Path) -> Path:
    """A new, empty folder in *parent*, in use until :func:`remove`."""
    parent.mkdir(parents=True, exist_ok=True)
    while True:
        folder = Path(tempfile.mkdtemp(prefix=_PREFIX, dir=parent))
        try:
            lock = _open(folder)
        except FileNotFoundError:
            continue                    # cleared before it could be locked
        try:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if folder.exists():
                _held[folder] = lock
                return folder
        except OSError as e:
            # No locks on this disk, so no other Presence can clear it either.
            log.debug("Could not lock %s: %s", folder, e)
            os.close(lock)
            return folder
        os.close(lock)


def remove(folder: Path) -> None:
    """Delete *folder*, which its window is done with."""
    shutil.rmtree(folder, ignore_errors=True)
    lock = _held.pop(folder, None)
    if lock is not None:
        os.close(lock)


def clear_abandoned(parent: Path,
                    keep: Callable[[Path], bool] = lambda _folder: False) -> None:
    """Delete the folders in *parent* that no Presence has, but for *keep*."""
    for folder in parent.glob(_PREFIX + "*"):
        try:
            lock = _open(folder)
        except OSError:
            continue
        try:
            # /tmp is everybody's.
            if os.fstat(lock).st_uid != os.getuid():
                continue
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if not keep(folder):
                log.info("Clearing %s, left behind by a crash", folder)
                shutil.rmtree(folder, ignore_errors=True)
        except OSError:
            continue                    # somebody has it
        finally:
            os.close(lock)


def _open(folder: Path) -> int:
    return os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
