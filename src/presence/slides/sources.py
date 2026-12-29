"""
sources.py — Which files and web addresses a deck is allowed to load.

A deck is a text file, and people send each other text files. When one is
opened, Presence builds it straight away. So a deck must not be able to
reach out and grab whatever it likes: a picture written as
``/home/you/private.png`` or ``https://tracker.example/pixel.png`` would be
loaded without anyone asking.

The rule is simple:

* A saved deck may load files from its own folder (and the folders inside
  it), and fonts from the installed theme folders.
* An unsaved draft has no folder yet, and every picture in it was put there
  by the person typing, so it may load local files from anywhere.
* Nothing loads from the web unless the deck asks, with ``remote_images:
  true`` in its frontmatter, *and* the person at the computer has allowed the
  site.  A deck cannot give itself permission.  The window asks; the command
  line has ``--remote-images``.
* Nothing loads from this computer's own network, ever (see web.py).
* ``data:`` addresses are always fine: the picture is written inside the
  address itself, so nothing is fetched.

:class:`SourcePolicy` answers the question for one deck.  Everything that
reads a picture checks with it first, and every WeasyPrint render gets
:meth:`SourcePolicy.fetcher` as a last line of defence, so a stylesheet or
an SVG cannot sneak a fetch past the checks either.  What only turns out
while fetching is noted, and :meth:`SourcePolicy.report` adds it to what the
build has to say.
"""
from __future__ import annotations

import logging
import os
import stat
from collections.abc import Container, Iterable
from functools import partial
from pathlib import Path
from urllib.error import URLError
from urllib.parse import unquote, urlparse
from urllib.request import Request

from . import limits, web, worker
from .addresses import as_a_file_name, is_file_address, local_path
from .theme_loader import file_state
from .utils import (bytes_too_large, limit_pictures, picture_damaged,
                    picture_too_large)

log = logging.getLogger(__name__)

__all__ = ["SourcePolicy", "wants_remote_images",
           "INLINE", "LOCAL", "REMOTE", "OUTSIDE", "REMOTE_OFF",
           "NOT_ALLOWED", "INSIDE", "UNSAFE"]

# What check() can say about a picture's address.
INLINE     = "inline"       # data: — the picture is inside the address
LOCAL      = "local"        # a file we may read
REMOTE     = "remote"       # a web address the deck asked for, and was allowed
OUTSIDE    = "outside"      # a file outside the places we may read
REMOTE_OFF = "remote-off"   # a web address, and the deck did not ask
NOT_ALLOWED = "not-allowed" # the deck asked, and nobody allowed that site
INSIDE     = "inside"       # a web address on this computer's own network
UNSAFE     = "unsafe"       # javascript:, vbscript: and anything else odd

_WEB = ("http", "https")

# Under which key of slide_info each thing found out while fetching is said.
_NETWORK, _LARGE, _UNLOADED = "network_images", "large_images", "unloaded_images"
_SLOW, _EXCESS = "slow_images", "excess_images"
_BECAUSE = ((web.LocalNetworkError, _NETWORK), (web.TooSlowError, _SLOW),
            (web.UsedUpError, _EXCESS), (limits.TooLarge, _LARGE))


def wants_remote_images(meta: dict | None) -> bool:
    """True when the frontmatter says ``remote_images: true``."""
    value = (meta or {}).get("remote_images")
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("true", "yes", "on", "1")


class SourcePolicy:
    """
    The places one deck may load pictures, fonts and stylesheets from.

    *folder* is the deck's own folder, or None for an unsaved draft.
    *extra_roots* are more folders that are always fine — the theme folders,
    which is where a theme's own fonts live.  *deck_asks* is whether the deck
    says ``remote_images: true``, and *sites* are the web sites the person at
    the computer has allowed it: none, unless the caller says otherwise.

    A draft (no folder) may read local files from anywhere, because the
    person typing put every picture in it.  Pass ``local_anywhere=False`` to
    say no to that too, as :meth:`data_only` does.
    """

    def __init__(self, folder: Path | str | None,
                 extra_roots=(), deck_asks: bool = False,
                 sites: Container[str] = frozenset(),
                 local_anywhere: bool | None = None) -> None:
        self.folder = Path(folder).resolve() if folder else None
        self.roots = [Path(r).resolve() for r in extra_roots if r]
        self.deck_asks = deck_asks
        self.sites = sites
        self.local_anywhere = (self.folder is None if local_anywhere is None
                               else local_anywhere)
        # What this policy has already learnt from the disk.  A policy lives
        # for one render, and a deck's pictures mostly sit in one or two
        # folders, so each folder's real path is worked out once and each
        # picture is looked at once.  Nothing is kept from one render to the
        # next, so a file that moves between them is seen to move.
        self._real_dirs: dict[Path, Path] = {}
        self._seen: dict[Path, os.stat_result | None] = {}
        # What went wrong while fetching: the address, and where to say so.
        self._problems: dict[str, str] = {}
        # What may still come from the web, for all the pictures together.
        self._web = web.Allowance()

    @classmethod
    def data_only(cls) -> SourcePolicy:
        """A policy that allows nothing but ``data:`` addresses."""
        return cls(None, local_anywhere=False)

    def offline(self) -> SourcePolicy:
        """The same policy, but for the web: nothing comes from there."""
        return SourcePolicy(self.folder, self.roots,
                            local_anywhere=self.local_anywhere)

    # ── One address at a time ────────────────────────────────────────────

    def check(self, src: str) -> tuple[str, Path | None]:
        """
        Say whether *src* may be loaded, and where the file is if it is local.

        Relative paths are read against the deck's folder.  Returns one of
        the constants at the top of this module, plus the file's path when
        the answer is LOCAL or OUTSIDE.
        """
        if not src:
            return UNSAFE, None
        if src.startswith("data:"):
            return INLINE, None

        try:
            scheme = urlparse(src).scheme
        except ValueError:              # http://[ and the like
            return UNSAFE, None
        if scheme in _WEB:
            return self._check_site(web.site_of(src)), None
        path = local_path(src)
        if path is None:
            return UNSAFE, None

        if not path.is_absolute():
            if self.folder is None:
                return (LOCAL if self.local_anywhere else OUTSIDE), path
            path = self.folder / path

        try:
            path = self._resolve(path)
        except (OSError, RuntimeError, ValueError):
            return OUTSIDE, path
        return (LOCAL if self._may_read(path) else OUTSIDE), path

    def as_named(self, src: str) -> str:
        """
        The picture address *src*, spelt the way its file is.

        A name with a space is often written with ``%20``, and a file can
        really be called that too.  So the address is taken as it stands if
        there is such a file, and is only read the other way if that finds one.
        A ``file://`` address is always written that way, so its file's path
        takes its place.
        """
        if is_file_address(src):
            verdict, path = self.check(src)
            found = verdict == LOCAL and path is not None and self.is_file(path)
            return str(local_path(src)) if found else src
        name = as_a_file_name(src)
        if name is None:
            return src
        verdict, path = self.check(src)
        if verdict != LOCAL or path is None or self.is_file(path):
            return src
        verdict, path = self.check(name)
        found = verdict == LOCAL and path is not None and self.is_file(path)
        return name if found else src

    def _check_site(self, site: str) -> str:
        if not self.deck_asks:
            return REMOTE_OFF
        if web.is_inside(site):
            return INSIDE
        return REMOTE if site in self.sites else NOT_ALLOWED

    def is_file(self, path: Path) -> bool:
        """Whether *path*, as check() returned it, is a file that is there."""
        found = self._look(path)
        return found is not None and stat.S_ISREG(found.st_mode)

    def too_large(self, path: Path) -> bool:
        """Whether the picture at *path* has more pixels than one may."""
        found = self._look(path)
        return found is not None and picture_too_large(path, found)

    def looked_at(self) -> dict[Path, tuple]:
        """Each file looked at so far and its state then, as file_state() has it."""
        return {path: (found.st_mtime_ns, found.st_size) if found else ()
                for path, found in self._seen.items()}

    def _look(self, path: Path) -> os.stat_result | None:
        if path not in self._seen:
            try:
                self._seen[path] = path.stat()
            except OSError:
                self._seen[path] = None
        return self._seen[path]

    def _resolve(self, path: Path) -> Path:
        """
        *path* with every link and ``..`` worked out, as Path.resolve() does.

        Resolving looks at each folder on the way down, which is a dozen
        look-ups for a picture deep in a home folder.  The folder is
        resolved once per policy; after that the picture itself is looked at
        once, and only a picture that is itself a link is resolved in full.
        """
        if path.name in ("", ".."):
            return path.resolve()
        parent = path.parent
        real_parent = self._real_dirs.get(parent)
        if real_parent is None:
            real_parent = self._real_dirs[parent] = parent.resolve()
        leaf = real_parent / path.name
        try:
            found = os.lstat(leaf)
        except OSError:
            self._seen[leaf] = None          # not there: nothing to follow
            return leaf
        if stat.S_ISLNK(found.st_mode):
            return leaf.resolve()
        self._seen[leaf] = found
        return leaf

    def allows_url(self, url: str) -> bool:
        """The same question for an absolute URL WeasyPrint wants to fetch."""
        verdict, _path = self.check(url)
        return verdict in (INLINE, LOCAL, REMOTE)

    def _may_read(self, path: Path) -> bool:
        if self.local_anywhere:
            return True
        for root in ([self.folder] if self.folder else []) + self.roots:
            if path == root or path.is_relative_to(root):
                return True
        return False

    # ── What fetching found out ──────────────────────────────────────────

    def note(self, url: str, problem: str) -> None:
        self._problems[unquote(url)] = problem

    @property
    def noted(self) -> dict[str, str]:
        """All that was noted, for the policy this one is a copy of."""
        return dict(self._problems)

    def report(self, slide_info: list[dict], failed: Iterable[str],
               noted: dict[str, str]) -> None:
        """
        Add to *slide_info* what went wrong with the pictures of each slide.

        Called once the page is laid out, because that is when they are
        fetched.  *failed* are the addresses WeasyPrint could make nothing of,
        and *noted* is what the policy that fetched them had to say.
        """
        self._problems.update(noted)
        failed = {unquote(url) for url in failed}
        failed_files = {self.check(url)[1] for url in failed
                        if url.startswith("file:")}
        for info in slide_info:
            for src in info["fetched_images"]:
                url = unquote(src)
                problem = self._problems.get(url) or (
                    _UNLOADED if url in failed else None)
                if problem:
                    info[problem].append(src)
            for src in info["local_images"]:
                path = self.check(src)[1]
                found = self._look(path) if path else None
                if path and found and (path in failed_files
                                       or picture_damaged(path, found)):
                    info["damaged_images"].append(src)

    # ── For WeasyPrint ───────────────────────────────────────────────────

    def fetcher(self):
        """A WeasyPrint URL fetcher that refuses anything this policy refuses."""
        return self.fetcher_class()()

    def fetcher_class(self):
        """fetcher()'s class, for the live path to add to."""
        from weasyprint.urls import URLFetcher, URLFetcherResponse

        # WeasyPrint opens pictures itself, so the limit has to be Pillow's.
        limit_pictures()
        policy = self

        class _ConfinedFetcher(URLFetcher):
            def __init__(self) -> None:
                super().__init__()
                self.refused: list[str] = []
                self._redirected = False

            def add_handler(self, handler) -> None:
                handler = web.guarded(handler)
                if handler is not None:
                    super().add_handler(handler)

            def open(self, url, data=None, timeout=None):
                # A redirect comes back in here, as a request.
                self._redirected = isinstance(url, Request)
                return super().open(url, data, timeout)

            def fetch(self, url, headers=None):
                redirected, self._redirected = self._redirected, False
                # A site that was allowed may send us on to another one, but
                # not to anything that is not the web.  Where it leads is
                # checked when connecting.
                if not (web.is_web(url) if redirected
                        else policy.allows_url(url)):
                    self.refused.append(url)
                    log.warning("Not loading %s — it is outside what this "
                                "presentation may read", url[:200])
                    raise ValueError(f"Refused by Presence: {url[:200]}")
                # Where a redirect leads is read by whoever was redirected.
                if redirected or not (web.is_web(url) or url.startswith("data:")):
                    return super().fetch(url, headers)
                return self._fetch_whole(url, headers)

            def _fetch_whole(self, url, headers):
                """
                A picture that is not a file, read in full and looked at.

                Its size cannot be known before, as a file's can.
                """
                ask = partial(super().fetch, url, headers)
                try:
                    if web.is_web(url):
                        worker.report("web", web.site_of(url))
                        response, body = policy._web.load(ask)
                    else:
                        response = ask()
                        body = limits.read_at_most(response,
                                                   limits.WEB_PICTURE_BYTES)
                    if bytes_too_large(body):
                        raise limits.TooLarge(f"Too large: {url[:200]}")
                except Exception as exc:
                    reason = exc.reason if isinstance(exc, URLError) else exc
                    policy.note(url, next(
                        (key for kind, key in _BECAUSE
                         if isinstance(reason, kind)), _UNLOADED))
                    raise
                return URLFetcherResponse(response.url, body, response.headers,
                                          response.status)

        return _ConfinedFetcher


def noting_fetcher(sources: SourcePolicy, files: dict):
    """
    The class of the policy's own fetcher, noting in *files* the state of
    every file it is asked for, and whether it was asked for a web address.
    """
    confined = sources.fetcher_class()

    class _NotingFetcher(confined):
        went_online = False

        def fetch(self, url, headers=None):
            if (path := local_path(url)) is not None:
                # Noted before reading, so a file that is missing now is
                # seen to arrive.
                files[path] = file_state(path)
            elif web.is_web(url):
                self.went_online = True
            return super().fetch(url, headers)

    return _NotingFetcher
