"""
self_contained.py — an HTML deck that needs nothing but its own file.

A build's HTML points at what it shows: the deck's pictures by their paths,
a theme's fonts and pictures by ``file://`` addresses into its folder.  That
is right for the build, which WeasyPrint lays out on this machine, and wrong
for the file Export HTML hands to somebody else, where every one of those
addresses leads nowhere.  ``self_contained()`` puts each of them into the
page as a ``data:`` URI.

Everything is read through the deck's ``SourcePolicy`` fetcher, the same one
the build used, so an exported page cannot carry a file the slides were not
allowed to show.  An address that is refused or cannot be read stays as it
was and is reported, which leaves the page no worse than before.

No GTK: the slide library has none.
"""
from __future__ import annotations

import base64
import html as _html
import logging
import mimetypes
import re
from pathlib import Path
from urllib.parse import urljoin

from .sources import SourcePolicy

log = logging.getLogger(__name__)

_IMG_SRC_RE    = re.compile(r'(<img\b[^>]*?\bsrc=")([^"]*)(")', re.IGNORECASE)
_STYLE_RE      = re.compile(r'(<style\b[^>]*>)(.*?)(</style>)',
                            re.IGNORECASE | re.DOTALL)
_STYLE_ATTR_RE = re.compile(r'(\bstyle=")([^"]*)(")', re.IGNORECASE)
_MIME_RE       = re.compile(r"[\w.+-]+/[\w.+-]+", re.ASCII)
_URL_RE        = re.compile(r'''url\(\s*(['"]?)([^'")]+?)\1\s*\)''',
                            re.IGNORECASE)


def _base_uri(base_url: str | None) -> str:
    """*base_url* (a folder path or a URL) as a URL relative ones join to."""
    if not base_url:
        return ""
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]+:", base_url):
        return base_url if base_url.endswith("/") else base_url + "/"
    return Path(base_url).resolve().as_uri() + "/"


def self_contained(page: str, policy: SourcePolicy,
                   base_url: str | None) -> tuple[str, list[str]]:
    """
    *page* with every picture and font it refers to put inside it.

    Returns the new page and the addresses left as they were, because the
    policy refused them or they could not be read.  Looks only where an
    address can be — an ``<img>``'s ``src``, and ``url()`` in a stylesheet or
    a ``style`` attribute — so a slide whose text talks about ``url(…)`` is
    left alone.
    """
    fetcher = policy.fetcher()
    base = _base_uri(base_url)
    found: dict[str, str | None] = {}
    kept: list[str] = []

    def data_uri(address: str) -> str | None:
        if not address or address.startswith(("data:", "#")):
            return None
        if address in found:
            return found[address]
        if Path(address).is_absolute():
            absolute = Path(address).as_uri()
        else:
            absolute = urljoin(base, address) if base else address
        uri = None
        try:
            response = fetcher.fetch(absolute)
            try:
                body = response.read()
            finally:
                close = getattr(response, "close", None)
                if close is not None:
                    close()
            kind = (getattr(response, "content_type", None)
                    or mimetypes.guess_type(absolute)[0]
                    or "application/octet-stream")
            # A web site says what it sent, and this goes into the page.
            if not _MIME_RE.fullmatch(kind):
                kind = "application/octet-stream"
            uri = f"data:{kind};base64,{base64.b64encode(body).decode('ascii')}"
        except Exception as exc:          # refused, missing, unreadable
            log.warning("Exported HTML keeps %s as an address: %s", address, exc)
            kept.append(address)
        found[address] = uri
        return uri

    def in_css(css: str) -> str:
        def one(m: re.Match) -> str:
            uri = data_uri(m.group(2).strip())
            return f"url({uri})" if uri else m.group(0)
        return _URL_RE.sub(one, css)

    def in_attr(value: str) -> str:
        # An attribute's quotes are written &quot;, so it is read unescaped
        # and written back escaped.
        if "url(" not in value:
            return value
        return _html.escape(in_css(_html.unescape(value)), quote=True)

    def img(m: re.Match) -> str:
        uri = data_uri(_html.unescape(m.group(2)))
        return f"{m.group(1)}{uri}{m.group(3)}" if uri else m.group(0)

    page = _STYLE_RE.sub(
        lambda m: m.group(1) + in_css(m.group(2)) + m.group(3),
        page)
    page = _STYLE_ATTR_RE.sub(
        lambda m: m.group(1) + in_attr(m.group(2)) + m.group(3),
        page)
    page = _IMG_SRC_RE.sub(img, page)
    return page, kept
