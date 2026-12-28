"""
web.py — Fetching a picture from the web, and from nowhere nearer.

A deck can name any address, also one that only works from here: the router's
page, a printer, a program on this computer.  Those are never fetched,
whatever the deck says and whoever allowed it.

A name says nothing about where it leads, so the check is made on the address
the name turns out to have, and the connection goes to that same address.
Looking it up a second time could give another answer.  A redirect opens a
new connection, so it is checked in the same way.

How long that may take, and how much may come in, is limited for each picture
and for all of them together (:class:`Allowance`).

Proxies are not used: behind one, the proxy looks the name up, and nothing
here can see where it leads.
"""
from __future__ import annotations

import http.client
import ipaddress
import re
import socket
import threading
import time
from collections.abc import Callable, Container, Iterable
from typing import Any
from urllib import request
from urllib.parse import urlsplit

from . import limits

__all__ = ["EVERY_SITE", "Allowance", "LocalNetworkError", "TooSlowError",
           "UsedUpError", "guarded", "is_inside", "is_web", "named_sites",
           "site_of"]

_NAT64 = ipaddress.ip_network("64:ff9b::/96")
_CSS_URL = re.compile(r"""url\(\s*['"]?\s*(https?://[^'")\s]+)""", re.IGNORECASE)


class _EverySite:
    """Holds every site: the answer of someone who allowed them all."""

    def __contains__(self, _site: object) -> bool:
        return True


EVERY_SITE: Container[str] = _EverySite()


class LocalNetworkError(OSError):
    """The address is on this computer or its own network."""


class TooSlowError(OSError):
    """The site did not send all of it in time."""


class UsedUpError(OSError):
    """This render has loaded as much from the web as it may."""


# ── Addresses ─────────────────────────────────────────────────────────────────

def is_web(address: str) -> bool:
    return address[:8].lower().startswith(("http://", "https://"))


def site_of(address: str) -> str:
    """The site a web address is on, or "" for one that cannot be read."""
    try:
        return (urlsplit(address).hostname or "").rstrip(".")
    except ValueError:
        return ""


def named_sites(addresses: Iterable[str], css: str = "") -> list[str]:
    """
    The sites *addresses* and the ``url()``s in *css* are on, each once.

    Leaves out the ones that would be refused in any case.
    """
    found = [site_of(address) for address in addresses if is_web(address)]
    found += [site_of(address) for address in _CSS_URL.findall(css)]
    return [site for site in dict.fromkeys(found) if site and not is_inside(site)]


def is_inside(site: str) -> bool:
    """
    Whether *site* is plainly on this computer or its network.

    Only what can be told without looking the name up: ``localhost``, and an
    address written as a number, in any of the ways one can be.
    """
    if site == "localhost" or site.endswith((".localhost", ".local")):
        return True
    try:
        found = socket.getaddrinfo(site, None, type=socket.SOCK_STREAM,
                                   flags=socket.AI_NUMERICHOST)
    except (OSError, UnicodeError):
        return False                    # a name, not a number
    return not all(_is_public(info[4][0]) for info in found)


def _is_public(address: str | int) -> bool:
    """Whether the numeric *address* is one anybody on the internet can reach."""
    try:
        ip = ipaddress.ip_address(str(address).partition("%")[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address):
        # An IPv4 address can travel inside an IPv6 one, and it is the inner
        # one that is reached.
        inner = ip.ipv4_mapped or ip.sixtofour or (ip.teredo or (None, None))[1]
        if inner is None and (ip in _NAT64 or int(ip) >> 32 == 0):
            inner = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
        if inner is not None:
            return _is_public(str(inner))
        if ip.is_site_local:
            return False
    return ip.is_global and not ip.is_multicast


# ── How long, and how much ────────────────────────────────────────────────────

_now = threading.local()


class _Deadline:
    """
    Cuts the connections made inside it once *seconds* are over.

    The time-out a socket has is for each piece, so a site that sends a byte
    a second never reaches it, and neither does one that is as slow about its
    headers.  Cutting the connection ends the wait wherever it is.
    """

    def __init__(self, seconds: float) -> None:
        self._ends = time.monotonic() + seconds
        self._lock = threading.Lock()
        self._open: list[socket.socket] = []
        self._timer = threading.Timer(seconds, self._cut)
        self._timer.daemon = True

    @property
    def left(self) -> float:
        """The seconds that are left, or :class:`TooSlowError`."""
        left = self._ends - time.monotonic()
        if left <= 0:
            raise TooSlowError("Out of time")
        return left

    def follow(self, connection: socket.socket) -> None:
        # A copy, because the original is taken over by the one for HTTPS.
        with self._lock:
            self._open.append(connection.dup())

    def _cut(self) -> None:
        with self._lock:
            for connection in self._open:
                try:
                    connection.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass                # it had ended already

    def __enter__(self) -> _Deadline:
        _now.deadline = self
        self._timer.start()
        return self

    def __exit__(self, _kind, exc, _trace) -> None:
        _now.deadline = None
        self._timer.cancel()
        with self._lock:
            for connection in self._open:
                connection.close()
            self._open.clear()
        # One that was cut can look like one that ended well.
        if isinstance(exc, Exception) or exc is None:
            if time.monotonic() >= self._ends:
                raise TooSlowError("It took too long") from exc


class Allowance:
    """What one render may still load from the web, in bytes and seconds."""

    def __init__(self) -> None:
        self.bytes = limits.WEB_ALL_BYTES
        self.seconds = limits.WEB_ALL_SECONDS

    def load(self, ask: Callable[[], Any]) -> tuple[Any, bytes]:
        """
        The response *ask* returns, and all of its body.

        Raises :class:`TooSlowError`, ``limits.TooLarge``, or
        :class:`UsedUpError` when it is the others that took too much.
        """
        if self.bytes <= 0 or self.seconds <= 0:
            raise UsedUpError("Nothing more may be loaded")
        most = min(limits.WEB_PICTURE_BYTES, self.bytes)
        began = time.monotonic()
        try:
            with _Deadline(min(limits.WEB_PICTURE_SECONDS, self.seconds)):
                response = ask()
                try:
                    body = limits.read_at_most(response, most)
                finally:
                    response.close()
        except limits.TooLarge as exc:
            self.bytes -= most
            if most < limits.WEB_PICTURE_BYTES:
                raise UsedUpError("Nothing more may be loaded") from exc
            raise
        finally:
            self.seconds -= time.monotonic() - began
        self.bytes -= len(body)
        return response, body


# ── Connections ───────────────────────────────────────────────────────────────

def _connect(address: tuple[str, int], timeout=None,
             source_address=None) -> socket.socket:
    """``socket.create_connection()``, to public addresses only."""
    host, port = address
    found = [info[4][0] for info in
             socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
    public = [ip for ip in found if _is_public(ip)]
    if not public:
        raise LocalNetworkError(f"{host} is on this computer or its network")
    deadline: _Deadline | None = getattr(_now, "deadline", None)
    failure: OSError | None = None
    for ip in public:
        if deadline is not None:
            timeout = min(timeout or deadline.left, deadline.left)
        try:
            connection = socket.create_connection((str(ip), port), timeout,
                                                  source_address)
            if deadline is not None:
                deadline.follow(connection)
            return connection
        except OSError as exc:
            failure = exc
    raise failure or OSError(f"Could not connect to {host}")


class _Connection(http.client.HTTPConnection):
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._create_connection = _connect


class _SecureConnection(http.client.HTTPSConnection):
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._create_connection = _connect


class _Handler(request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(_Connection, req)


class _SecureHandler(request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_SecureConnection, req,
                            context=self._context)  # type: ignore[attr-defined]


def guarded(handler: request.BaseHandler) -> request.BaseHandler | None:
    """
    What a URL opener should use in place of *handler*.

    None for the ones that would reach the network some other way.
    """
    if isinstance(handler, (request.ProxyHandler, request.FTPHandler)):
        return None
    if isinstance(handler, request.HTTPSHandler):
        return _SecureHandler()
    if isinstance(handler, request.HTTPHandler):
        return _Handler()
    return handler
