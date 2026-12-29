"""
pres_folder.py — A .pres bundle's working folder.

A bundle is a folder pretending to be a file: while one is open it is
unpacked in a folder of the cache, and every save packs that folder again
(:mod:`bundle_packer`).  This is the folder itself.  Which bundle is open is
:mod:`document_controller`'s, and what goes in one is ``slides/bundle.py``'s.
"""

from __future__ import annotations

import logging
import shutil
from pathlib import Path

from . import scratch
from .i18n import _
from .session import newest_autosave
from .slides import bundle, guide, limits
from .slides.archive import ArchiveRefused, open_zip, safe_extract

log = logging.getLogger(__name__)

#: What :func:`unpack` raises for a file that is not a bundle it can open.
UNPACK_ERRORS = (ArchiveRefused, OSError)


def make_folder() -> Path:
    """A new, empty working folder."""
    return scratch.make(scratch.bundles_folder())


def unpack(pres_path: Path, folder: Path) -> None:
    """
    Unpack the bundle at *pres_path* into *folder*.

    It is checked first (see slides/archive.py), so a file that would unpack
    to something enormous is refused rather than allowed to fill the disk.
    """
    with open_zip(pres_path) as zf:
        safe_extract(zf, folder, limits.BUNDLE)


def holds(folder: Path | None, path: Path) -> bool:
    """True when *path* is inside the working folder *folder*."""
    if not folder:
        return False
    try:
        return path.resolve().is_relative_to(folder.resolve())
    except (OSError, RuntimeError):
        return False


def fill(folder: Path, text: str, slides: Path | None,
         old_folder: Path | None) -> list[str]:
    """
    Put what the deck uses into the new working folder *folder*.

    From another bundle's *old_folder* that is all of it.  From a loose .md
    at *slides* it is what the deck in *text* points at, and from a deck that
    was never saved (*slides* is None) the guide's pictures it uses.  Returns
    what went wrong, as sentences.
    """
    if slides and old_folder:
        try:
            # The deck itself is written from the editor.  A file of that
            # name in a folder below is one of its own.
            shutil.copytree(
                old_folder, folder, dirs_exist_ok=True,
                ignore=lambda where, _names: (
                    [bundle.SLIDES_NAME] if Path(where) == old_folder else []))
        except OSError as e:
            log.warning("Could not copy the bundle's files: %s", e)
            return [_("Could not copy the bundle's files: {error}").format(error=e)]
    elif slides:
        return copy_out(text, slides.parent, folder)
    return copy_guide_pictures(text, folder)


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


def copy_guide_pictures(text: str, dest: Path) -> list[str]:
    """
    Copy the guide's pictures that the unsaved deck *text* uses to *dest*.

    Until it is saved, such a deck reads them where the app is installed
    (see slides/guide.py).
    """
    return copy_out(text, guide.FOLDER, dest, whole_assets=False)


def remove(folder: Path | None) -> None:
    """Delete a working folder that is no longer needed."""
    if folder:
        scratch.remove(folder)


def clear_abandoned() -> None:
    """
    Delete the working folders that a crash left behind.

    One whose deck was saved before the newest autosave stays for now.  That
    autosave may be of this deck, and a picture added since the save is only
    in here.  Once the autosave is restored or discarded, the next start
    clears the folder.
    """
    autosaved = newest_autosave()

    def unsaved(folder: Path) -> bool:
        try:
            return (folder / bundle.SLIDES_NAME).stat().st_mtime <= autosaved
        except OSError:
            return False                # never got as far as a deck

    for parent in (scratch.bundles_folder(), scratch.temp_folder()):
        scratch.clear_abandoned(parent, keep=unsaved)
