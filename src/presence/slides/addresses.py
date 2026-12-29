"""
addresses.py — Which file a picture's address means.

An address in a deck can be a path, a path with ``%20`` in it, or a
``file://`` address.  Everything that has to find the file asks here, so that
the check, the layout, the filters and the live slide all look at the same
one.  Whether it may be read is another question: see sources.py.

Pure strings, but for :func:`file_for`, which looks for the file.
"""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import quote, unquote, urlparse
from urllib.request import url2pathname

__all__ = ["CANNOT_HOLD", "address_for", "as_a_file_name", "file_for",
           "is_file_address", "local_path"]

#: What an address in a picture's tag cannot hold: it ends at a space or a
#: closing bracket, and quotes begin a title.
CANNOT_HOLD = re.compile(r'[\s()"\']+')

_THIS_COMPUTER = ("", "localhost")


def is_file_address(address: str) -> bool:
    """Whether *address* is written as ``file:``, and not as a path."""
    return address[:5].lower() == "file:"


def local_path(address: str, folder: Path | str | None = None) -> Path | None:
    """
    The file *address* means, with a relative one read from *folder*.

    None when it is no file on this computer: a web address, a ``data:`` one,
    a file on another machine, or nothing that can be read.
    """
    if not address or address.startswith("data:"):
        return None
    try:
        parsed = urlparse(address)
        if parsed.scheme == "file":
            if parsed.netloc.lower() not in _THIS_COMPUTER:
                return None
            path = Path(url2pathname(parsed.path))
        elif len(parsed.scheme) > 1:
            # A one-letter "scheme" is a Windows drive, not a scheme.
            return None
        else:
            path = Path(address)
    except (OSError, ValueError):       # file:////server/x, http://[
        return None
    return Path(folder) / path if folder else path


def as_a_file_name(address: str) -> str | None:
    """
    *address* with ``%20`` read as a space, and the like.

    That is how other Markdown editors write such a name.  None when it comes
    to the same thing, or to something no file can be called.
    """
    if "%" not in address:
        return None
    name = unquote(address)
    return None if name == address or "\0" in name else name


def file_for(address: str) -> Path | None:
    """
    The file that is there for *address*, or None.

    A file can really have ``%20`` in its name, so the address is first taken
    as it stands.
    """
    for spelt in (address, as_a_file_name(address)):
        path = local_path(spelt) if spelt else None
        try:
            if path is not None and path.is_file():
                return path
        except (OSError, ValueError):
            continue
    return None


def address_for(path: Path) -> str:
    """
    *path* as a picture's tag can hold it, with a space as ``%20``.

    Only what has to be is written as a code, so the address stays readable.
    A ``%`` of the name's own has to be once there is a code beside it.
    """
    address = str(path)
    if not CANNOT_HOLD.search(address):
        return address
    return CANNOT_HOLD.sub(lambda m: quote(m[0], safe=""),
                           address.replace("%", "%25"))
