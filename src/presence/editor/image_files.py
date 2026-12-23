"""
image_files.py — Copying pictures next to the deck.

A slide's picture is a path in the Markdown, so the picture has to be
somewhere that path can say.  Everything here is files and strings.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
from pathlib import Path

from ..i18n import _, ngettext
from ..model import parse_deck

log = logging.getLogger(__name__)

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif",
              ".svg", ".webp", ".bmp", ".tiff"}

# Characters a slide's image source cannot carry.  The syntax ends the
# source at whitespace or a closing paren, so a picture called
# "My Holiday Photo.png" produces a tag that parses as no image at all,
# and "shot(1).png" produces one truncated to "shot(1".  Presence owns
# the copy it puts in assets/, so it names that copy something the
# document can actually refer to.
UNSAFE_IN_SRC = re.compile(r'[\s()"\']+')

# A document-portal handout: one directory per file, holding that file
# and nothing else.  It is what a file chooser returns when the app
# cannot reach the real folder, and mkdir() inside it is EPERM however
# often it is retried.  Worth recognising by sight, because the failure
# it causes has nothing to do with the picture being added.
_PORTAL_DIR_RE = re.compile(r'^/run/(?:flatpak/doc|user/\d+/doc)/')


def same_file(a: Path, b: Path) -> bool:
    """True when *a* and *b* hold the same bytes, so a copy can be skipped."""
    try:
        if a.samefile(b):
            return True
    except OSError:
        pass
    try:
        if a.stat().st_size != b.stat().st_size:
            return False
        return a.read_bytes() == b.read_bytes()
    except OSError:
        return False


def name_list(names: list[str], shown: int = 3) -> str:
    """The first few *names*, and how many more there are."""
    listed = ", ".join(names[:shown])
    rest = len(names) - shown
    if rest <= 0:
        return listed
    # Translators: "a.png, b.png, c.png and 2 more".
    return ngettext("{names} and {count} more", "{names} and {count} more",
                    rest).format(names=listed, count=rest)


def asset_name(src: Path) -> str:
    """A file name for assets/ that a slide's image source can hold."""
    stem = UNSAFE_IN_SRC.sub("-", src.stem).strip("-")
    return (stem or "image") + src.suffix


def is_portal_path(path: Path) -> bool:
    """Whether *path* is a handout that lasts only as long as this run."""
    return bool(_PORTAL_DIR_RE.match(str(path)))


def description_from(name: Path) -> str:
    """A first guess at a picture's description, from its file name."""
    return name.stem.replace("-", " ").replace("_", " ")


class DeckFolder:
    """The folder a deck's pictures go in, once the deck has one."""

    def __init__(self, document: Path | None = None) -> None:
        #: The Markdown file, or None for a draft that was never saved.
        self.document = document

    def copy_in(self, src: Path) -> str | None:
        """
        Copy *src* next to the document and return the path to write.

        Returns None when there is nowhere to copy to or the copy failed;
        the caller decides what to say about that.  An existing file of the
        same name is reused only when it is the same picture — otherwise a
        second "shot.png" from a different folder would silently replace the
        first one's contents in the document.
        """
        if not self.document:
            return None
        assets_dir = self.document.parent / "assets"
        try:
            assets_dir.mkdir(exist_ok=True)
            name = asset_name(src)
            dst = assets_dir / name
            stem, suffix = Path(name).stem, Path(name).suffix
            counter = 2
            while dst.exists() and not same_file(src, dst):
                dst = assets_dir / f"{stem}-{counter}{suffix}"
                counter += 1
            if not dst.exists():
                shutil.copy2(src, dst)
            return f"assets/{dst.name}"
        except OSError as exc:
            log.warning("Could not copy image %s into assets: %s", src, exc)
            return None

    def why_failed(self, src: Path) -> str:
        """
        Which half of the copy is impossible: reading it, or writing it.

        Worth asking separately because the two have opposite remedies and
        the wrong one wastes the writer's time.  The common case is that the
        picture is perfectly readable and the *document* sits somewhere the
        assets folder cannot be created, which is not the picture's folder's
        fault.
        """
        if not self.document:
            return "unsaved"
        parent = self.document.parent
        if is_portal_path(parent) or not os.access(parent, os.W_OK):
            return "document"
        try:
            if not src.exists():
                return "source"
        except OSError:
            return "source"
        return "source" if not os.access(src, os.R_OK) else "unknown"

    def cannot_write(self) -> str:
        """What to say when assets/ cannot be made next to the document."""
        name = self.document.name if self.document else "this presentation"
        return (_("Presence could not create an 'assets' folder next to '{name}', "
                  "so it has nowhere to put the picture. Move the presentation into "
                  "Documents, Pictures, Downloads or Desktop, or use Save as to put "
                  "it there.").format(name=name))

    def adopt(self, text: str) -> tuple[str, int]:
        """
        *text* with the pictures from elsewhere on disk copied in here.

        An unsaved draft points at its pictures with full paths, because it
        has no folder to copy them into yet.  A saved deck may only read its
        own folder (see slides/sources.py), so when a draft is saved for
        the first time its pictures are copied next to it and the tags are
        changed to point at the copies.  Also returns how many were copied.
        """
        if not self.document:
            return text, 0
        folder = self.document.parent.resolve()

        changes = []
        for p in (p for s in parse_deck(text).slides for p in s.pictures):
            start, end = p.src_span
            src = Path(text[start:end])
            if not src.is_absolute():
                continue
            try:
                src = src.resolve()
            except (OSError, RuntimeError):
                continue
            if src.is_relative_to(folder) or not src.is_file():
                continue
            copied = self.copy_in(src)
            if copied is not None:
                changes.append((start, end, copied))

        # Last first, so the positions of the earlier ones stay right.
        for start, end, copied in reversed(changes):
            text = text[:start] + copied + text[end:]
        return text, len(changes)
