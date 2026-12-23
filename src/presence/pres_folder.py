"""
pres_folder.py — A .pres bundle's working folder.

A bundle is a folder pretending to be a file: while one is open it is
unpacked in a temporary folder, and every save packs that folder again.
This is the disk half of that.  Which bundle is open is
:mod:`document_controller`'s, and what goes in one is ``slides/bundle.py``'s.
"""

from __future__ import annotations

import logging
import os
import shutil
import tempfile
import zipfile
from pathlib import Path

from .slides import bundle
from .slides.archive import (PRES_MAX_BYTES, PRES_MAX_ENTRIES, ArchiveRefused,
                             safe_extract)

log = logging.getLogger(__name__)

#: What :func:`unpack` raises for a file that is not a bundle it can open.
UNPACK_ERRORS = (zipfile.BadZipFile, ArchiveRefused, OSError)


def make_folder() -> Path:
    """
    A new, empty working folder.

    In the shared /tmp under Flatpak, whose own $TMPDIR is private: the PDF
    built in here has to be reachable by the viewer the OpenURI portal starts.
    """
    base = "/tmp" if os.environ.get("FLATPAK_ID") else None
    return Path(tempfile.mkdtemp(prefix="presence-", dir=base))


def unpack(pres_path: Path, folder: Path) -> None:
    """
    Unpack the bundle at *pres_path* into *folder*.

    It is checked first (see slides/archive.py), so a file that would unpack
    to something enormous is refused rather than allowed to fill the disk.
    """
    with zipfile.ZipFile(pres_path, "r") as zf:
        safe_extract(zf, folder, max_bytes=PRES_MAX_BYTES,
                     max_entries=PRES_MAX_ENTRIES)


def holds(folder: Path | None, path: Path) -> bool:
    """True when *path* is inside the working folder *folder*."""
    if not folder:
        return False
    try:
        return path.resolve().is_relative_to(folder.resolve())
    except (OSError, RuntimeError):
        return False


def pack(pres_path: Path, slides: Path) -> None:
    """
    Pack the folder *slides* is in over the bundle at *pres_path*.

    The zip is written beside the bundle and then moved over it, so a failed
    write never leaves half a file.  Raises OSError if it was not written.
    """
    tmp = pres_path.with_suffix(".pres~")
    try:
        bundle.pack(tmp, slides.parent, slides)
        tmp.replace(pres_path)
    except OSError:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def fill(folder: Path, text: str, slides: Path | None,
         old_folder: Path | None) -> list[str]:
    """
    Put what the deck uses into the new working folder *folder*.

    From another bundle's *old_folder* that is all of it.  From a loose .md
    at *slides* it is what the deck in *text* points at.  Returns what went
    wrong, as sentences.
    """
    if slides and old_folder:
        try:
            shutil.copytree(old_folder, folder, dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns(bundle.SLIDES_NAME))
        except OSError as e:
            log.warning("Could not copy the bundle's files: %s", e)
            return [f"Could not copy the bundle's files: {e}"]
    elif slides:
        return copy_out(text, slides.parent, folder)
    return []


def copy_out(text: str, source: Path, dest: Path,
             whole_assets: bool = True) -> list[str]:
    """
    Copy the files the deck in *text* points at from *source* to *dest*.

    Returns what went wrong, as sentences.
    """
    problems = bundle.copy_deck_files(text, source, dest, whole_assets)
    for problem in problems:
        log.warning("%s", problem)
    return problems


def remove(folder: Path | None) -> None:
    """Delete a working folder that is no longer needed."""
    if folder and folder.exists():
        shutil.rmtree(folder, ignore_errors=True)
