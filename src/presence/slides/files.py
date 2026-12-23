"""
files.py — Writing a file without ever leaving half of one.

Opening a file for writing empties it first, so a full disk or a crash at that
moment costs the writer the old version as well as the new.  :func:`write_file`
writes the new version beside the old one, and swaps them once it is complete.
"""

from __future__ import annotations

import errno
import os
import secrets
import shutil
import stat
from pathlib import Path

#: The folder does not take a second file, though the file itself may still be
#: writable: a locked folder, or a file mounted on its own.
_NO_ROOM_BESIDE = {errno.EACCES, errno.EPERM, errno.EROFS, errno.EBUSY, errno.EXDEV}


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
