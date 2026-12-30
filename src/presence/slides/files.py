"""
files.py — Reading a text as it was written, and writing it back whole.

Opening a file for writing empties it first, so a full disk or a crash at that
moment costs the writer the old version as well as the new.  :func:`write_file`,
which every file Presence keeps goes through, writes the new version beside the
old one, and swaps them once it is complete.

A deck may come from any editor.  :func:`read_text` says how its characters
and line endings were stored next to what it says, so that a save changes only
what the writer changed.
"""

from __future__ import annotations

import errno
import os
import secrets
import shutil
import stat
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import IO

from . import limits
from .message import Message

#: The folder does not take a second file, though the file itself may still be
#: writable: a locked folder, or a file mounted on its own.
_NO_ROOM_BESIDE = {errno.EACCES, errno.EPERM, errno.EROFS, errno.EBUSY, errno.EXDEV}


#: How a file that is not Unicode is read: Western European, as Windows has it.
LEGACY_ENCODING = "cp1252"

#: The marks a file can open with to say how it is stored.
_MARKS = (
    (b"\xef\xbb\xbf", "utf-8"),
    (b"\xff\xfe",     "utf-16-le"),
    (b"\xfe\xff",     "utf-16-be"),
)


class NotTextError(ValueError):
    """The file holds something other than text, or far too much of it."""

    def __init__(self, reason: str = Message("this is not a text file")) -> None:
        super().__init__(reason)


@dataclass(frozen=True)
class TextFormat:
    """How a text is stored on disk, apart from what it says."""

    encoding: str   = "utf-8"
    mark:     bytes = b""
    newline:  str   = "\n"

    @property
    def guessed(self) -> bool:
        """Whether the encoding is a guess: the file is not Unicode."""
        return self.encoding == LEGACY_ENCODING

    def fitting(self, text: str) -> TextFormat:
        """This format, or the UTF-8 one if it has no room for *text*."""
        try:
            text.encode(self.encoding)
        except UnicodeEncodeError:
            return replace(self, encoding="utf-8", mark=b"")
        return self

    def encode(self, text: str) -> bytes:
        """The bytes that store *text*, which has to be :meth:`fitting`."""
        return self.mark + text.replace("\n", self.newline).encode(self.encoding)


class NotOrdinaryError(OSError):
    """There is something at the path that is not a file on a disk."""

    def __init__(self, path: Path) -> None:
        super().__init__(errno.EINVAL, "Not an ordinary file", str(path))


def open_ordinary(path: Path) -> IO[bytes]:
    """
    *path*, open for reading, if it is an ordinary file.

    A pipe can be called ``talk.md`` too.  Opening one waits until somebody
    writes to it, and a device can go on for ever.  Raises OSError.
    """
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
    try:
        mode = os.fstat(fd).st_mode
        if stat.S_ISDIR(mode):
            raise IsADirectoryError(errno.EISDIR, os.strerror(errno.EISDIR),
                                    str(path))
        if not stat.S_ISREG(mode):
            raise NotOrdinaryError(path)
        return os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise


def read_text(path: Path, piped: bool = False) -> tuple[str, TextFormat]:
    """
    The text of *path* with plain ``\\n`` line endings, and how it is stored.

    Raises OSError, or :class:`NotTextError`, also for one of more than
    ``limits.TEXT_BYTES`` or one that is no ordinary file.  A file with more than one kind
    of line ending is given the one it uses most.

    With *piped* the text may also come out of another program, which is waited
    for.  That is for the command line; a window would stop answering.
    """
    try:
        with path.open("rb") if piped else open_ordinary(path) as file:
            raw = limits.read_at_most(file, limits.TEXT_BYTES)
    except NotOrdinaryError:
        raise NotTextError from None
    except limits.TooLarge:
        raise NotTextError(Message(
            "it is larger than {size}",
            size=limits.megabytes(limits.TEXT_BYTES))) from None
    encoding, mark = "", b""
    for known, name in _MARKS:
        if raw.startswith(known):
            encoding, mark = name, known
            break
    text = None
    # Any bytes at all can be read as Western European, or nearly, so that is
    # tried last.  What is read that way is written back byte for byte.
    for name in (encoding,) if encoding else ("utf-8", LEGACY_ENCODING):
        try:
            text = raw[len(mark):].decode(name)
        except UnicodeDecodeError:
            continue
        encoding = name
        break
    if text is None or "\0" in text:
        raise NotTextError

    pairs = text.count("\r\n")
    ends = {"\r\n": pairs, "\n": text.count("\n") - pairs,
            "\r": text.count("\r") - pairs}
    newline = max(ends, key=lambda end: ends[end]) if any(ends.values()) else "\n"
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return text, TextFormat(encoding, mark, newline)


# What the file is called that a new version is written to, beside the old one.
_TEMPORARY = ".presence-"


def is_temporary(path: Path) -> bool:
    """Whether *path* is a file somebody is still writing."""
    return path.name.startswith(_TEMPORARY) and path.name.endswith("~")


def write_file(path: Path, data: str | bytes, sync: bool = True) -> None:
    """
    Make *data* the contents of *path*, or raise OSError and leave it alone.

    Text is written as UTF-8.  See :func:`write_with`, which this is the
    simple form of.
    """
    raw = data.encode("utf-8") if isinstance(data, str) else data

    def write(file: IO[bytes]) -> None:
        file.write(raw)
    write_with(path, write, sync)


def write_with(path: Path, write: Callable[[IO[bytes]], None],
               sync: bool = True) -> None:
    """
    Make what *write* puts into the file it is given the contents of *path*.

    If that raises, *path* stays as it was.  A link is followed, and the file
    keeps its permissions.  Where a swap is impossible, or would change more
    than the contents (a file with a second name, or one owned by somebody
    else), the file is written in place.

    Without *sync* the disk may take its time.  The file is still never half
    written, but after a power cut it may be the old one; that is for files
    nobody would miss.
    """
    target = Path(os.path.realpath(path))
    try:
        before = target.stat()
    except FileNotFoundError:
        before = None

    if before is not None:
        # A swap needs only the folder's permission, so ask for the file's.
        if not os.access(target, os.W_OK):
            raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), str(path))
        if (not stat.S_ISREG(before.st_mode) or before.st_nlink > 1
                or before.st_uid != os.getuid()):
            _write_in_place(target, write)
            return

    tmp = target.with_name(f"{_TEMPORARY}{secrets.token_hex(6)}~")
    try:
        _write_new(tmp, write, sync)
        if before is not None:
            shutil.copystat(target, tmp)
            os.utime(tmp)               # all of it but the time
        os.replace(tmp, target)
    except OSError as e:
        tmp.unlink(missing_ok=True)
        # *write* may have failed to read something, which is not about *path*.
        ours = e.filename in (None, str(tmp))
        if not (ours and e.errno in _NO_ROOM_BESIDE):
            if ours:
                e.filename, e.filename2 = str(path), None   # not *tmp*'s name
            raise
        _write_in_place(target, write)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def _write_new(path: Path, write: Callable[[IO[bytes]], None], sync: bool) -> None:
    """Write a new file, and with *sync* wait until it is really on the disk."""
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_EXCL, 0o666)
    with os.fdopen(fd, "w+b") as f:
        write(f)
        if sync:
            f.flush()
            os.fsync(f.fileno())


def _write_in_place(path: Path, write: Callable[[IO[bytes]], None]) -> None:
    """Empty *path* only once everything that goes in it is at hand."""
    with tempfile.TemporaryFile() as ready:
        write(ready)
        ready.seek(0)
        with path.open("wb") as f:
            shutil.copyfileobj(ready, f)


def swap_folder(new: Path, dest: Path, spare: Path) -> None:
    """
    Put the folder *new* where *dest* is, or raise OSError and leave *dest*.

    The old folder is kept at *spare*, a free name on the same disk, and goes
    back if the new one cannot take its place.
    """
    if not dest.exists():
        new.replace(dest)
        return
    dest.replace(spare)
    try:
        new.replace(dest)
    except OSError:
        spare.replace(dest)
        raise
