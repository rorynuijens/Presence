"""
files.py — Reading a text as it was written, and writing it back whole.

Opening a file for writing empties it first, so a full disk or a crash at that
moment costs the writer the old version as well as the new.  :func:`write_file`
writes the new version beside the old one, and swaps them once it is complete.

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
from dataclasses import dataclass, replace
from pathlib import Path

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
    """The file holds something other than text."""

    def __init__(self) -> None:
        super().__init__("this is not a text file")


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


def read_text(path: Path) -> tuple[str, TextFormat]:
    """
    The text of *path* with plain ``\\n`` line endings, and how it is stored.

    Raises OSError, or :class:`NotTextError`.  A file with more than one kind
    of line ending is given the one it uses most.
    """
    raw = path.read_bytes()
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


def write_file(path: Path, data: str | bytes) -> None:
    """
    Make *data* the contents of *path*, or raise OSError and leave it alone.

    Text is written as UTF-8.  A link is followed, and the file keeps its
    permissions.  Where a swap is impossible, or would change more than the
    contents (a file with a second name, or one owned by somebody else), the
    file is written in place.
    """
    raw = data.encode("utf-8") if isinstance(data, str) else data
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
            target.write_bytes(raw)
            return

    tmp = target.with_name(f".presence-{secrets.token_hex(6)}~")
    try:
        _write_new(tmp, raw)
        if before is not None:
            shutil.copystat(target, tmp)
            os.utime(tmp)               # all of it but the time
        os.replace(tmp, target)
    except OSError as e:
        tmp.unlink(missing_ok=True)
        if e.errno not in _NO_ROOM_BESIDE:
            e.filename, e.filename2 = str(path), None   # not the name of *tmp*
            raise
        target.write_bytes(raw)


def _write_new(path: Path, raw: bytes) -> None:
    """Write a new file, and wait until it is really on the disk."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)
    with os.fdopen(fd, "wb") as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
