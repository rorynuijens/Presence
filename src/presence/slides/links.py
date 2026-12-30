"""
links.py — Where the links on a slide go.

A PDF has no folder of its own, so WeasyPrint makes every address in it a
complete one.  ``[sheet](budget.xlsx)`` became ``file:///home/you/…``: it
works on no other computer, and shows whoever gets the PDF how the writer's
folders are named.  So a link that is not an address on the internet keeps its
words and loses its link, and the problem list says so.  ``www.example.org``
is one that only lacks its ``https://``.

Pure strings, no GTK.
"""

from __future__ import annotations

from functools import lru_cache
from urllib.parse import unquote, urlparse

from markdown_it import MarkdownIt
from markdown_it.token import Token

_md = MarkdownIt("commonmark", {"html": False}).enable(["table"])


def complete(address: str) -> str | None:
    """*address* as it can go into a PDF, or None when it cannot."""
    if address.lower().startswith("www."):
        return "https://" + address
    if address.startswith("//"):
        return "https:" + address
    if address.startswith("#"):
        return address
    try:
        # A one-letter "scheme" is a Windows drive, not a scheme.
        return address if len(urlparse(address).scheme) > 1 else None
    except ValueError:                  # http://[
        return None


def set_right(tokens: list[Token]) -> None:
    """Complete the links in *tokens*, and take out those that cannot be."""
    for token in tokens:
        if not token.children:
            continue
        kept, dropping = [], False
        for child in token.children:
            if child.type == "link_open":
                address = complete(str(child.attrGet("href") or ""))
                dropping = address is None
                if address is not None:
                    child.attrSet("href", address)
            if not (dropping and child.type in ("link_open", "link_close")):
                kept.append(child)
        token.children = kept


@lru_cache(maxsize=1024)
def left_out(markdown: str) -> tuple[str, ...]:
    """The addresses in *markdown* that :func:`set_right` takes out."""
    if "]" not in markdown:             # neither [a](b) nor [a][b]
        return ()
    found = [str(child.attrGet("href") or "")
             for token in _md.parse(markdown) for child in token.children or ()
             if child.type == "link_open"]
    return tuple(dict.fromkeys(
        unquote(address) for address in found if complete(address) is None))
