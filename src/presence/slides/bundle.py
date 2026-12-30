"""
bundle.py — What goes into a .pres file, and what comes out of one.

A .pres file is a zip.  While it is open, it is unpacked into a working
folder: ``slides.md`` holds the deck, and everything else the deck uses sits
beside it.  These functions know nothing about windows, so the CLI and the
tests can use them directly.

* :func:`pack` writes the working folder back into the zip.  It takes
  every file, because a deck can use files anywhere in its folder: a
  ``logo.png`` at the top, pictures in ``assets/photos/``, its own theme.
* :func:`referenced_files` lists the files a deck points at, so that saving
  a loose ``.md`` as a bundle (or a bundle as a loose ``.md``) can take
  them along.
* :func:`carry_theme` puts a copy of the deck's theme into ``theme/``, so
  the deck looks the same on a machine that does not have that theme.
"""

from __future__ import annotations

import filecmp
import shutil
import tempfile
from pathlib import Path

from .archive import write_zip
from .files import is_temporary, swap_folder
from .frontmatter import parse_frontmatter
from .message import Message
from .splitter import split_slides
from .syntax import pictures
from .theme_loader import DECK_THEME_DIR, load_theme_from_dir, theme_folder
from .addresses import as_a_file_name

# The name of the deck inside the bundle.
SLIDES_NAME = "slides.md"


def files_in(folder: Path) -> list[Path]:
    """
    Every file under *folder*, in order.

    Symbolic links are left out, so a link can never pull in a file from
    outside the folder.  A file that is still being written is left out too:
    a save may write the deck while the bundle is being packed.
    """
    return [path for path in sorted(folder.rglob("*"))
            if path.is_file() and not path.is_symlink()
            and not is_temporary(path)]


def pack(zip_path: Path, folder: Path, md_path: Path) -> None:
    """
    Write *folder* into a zip at *zip_path*, with *md_path* as the deck.

    Every file under *folder* goes in, at the same place relative to it,
    except the zip itself when that is inside *folder*.  A bundle already at
    *zip_path* is replaced once the new one is complete.
    """
    inside = [(md_path, SLIDES_NAME)]
    for path in files_in(folder):
        name = path.relative_to(folder).as_posix()
        if name != SLIDES_NAME and path.resolve() != zip_path.resolve():
            inside.append((path, name))
    write_zip(zip_path, inside)


def _inside(folder: Path, src: str) -> Path | None:
    """*src* as a file inside *folder*, or None if it points anywhere else."""
    if not src or "://" in src or src.startswith("data:"):
        return None
    candidate = Path(src)
    if candidate.is_absolute():
        return None
    try:
        resolved = (folder / candidate).resolve()
        if not resolved.is_relative_to(folder.resolve()):
            return None
    except (OSError, RuntimeError, ValueError):
        return None
    return resolved if resolved.is_file() else None


def _picture(folder: Path, src: str) -> Path | None:
    """The same for a picture, whose name may be written with ``%20`` in it."""
    return _inside(folder, src) or _inside(folder, as_a_file_name(src) or "")


def referenced_files(text: str, folder: Path) -> list[Path]:
    """
    The files inside *folder* that the deck *text* points at.

    That is every picture with a relative address, plus the frontmatter's
    ``logo`` and ``custom_css``.  Addresses on the web, absolute paths and
    paths that climb out of *folder* are left out, because they do not
    belong to the deck's folder and would not travel with it.
    """
    meta, body = parse_frontmatter(text)
    named = [_picture(folder, slide[slice(*p.src_span)])
             for slide in split_slides(body) for p in pictures(slide)]
    named += [_inside(folder, str(meta[k])) for k in ("logo", "custom_css")
              if meta.get(k)]
    found: list[Path] = []
    for path in named:
        if path is not None and path not in found:
            found.append(path)
    return found


def copy_deck_files(text: str, old_folder: Path, new_folder: Path,
                    whole_assets: bool = True) -> list[str]:
    """
    Copy what the deck needs from *old_folder* into *new_folder*.

    The whole ``assets/`` folder goes, and the deck's own ``theme/``, plus each file the
    deck points at from anywhere else in its folder, kept at the same
    relative place so the deck's addresses still work.  Without
    *whole_assets*, only the pictures in use go: a loose deck may share its
    ``assets/`` with others.

    A file that is already in *new_folder* is never replaced, because it may
    belong to another deck.  Returns the problems as sentences; an empty list
    means everything the deck needs is there.
    """
    problems: list[str] = []

    def copy_new(src: str, dest: str) -> str:
        if not Path(dest).exists():
            return shutil.copy2(src, dest)
        if not filecmp.cmp(src, dest, shallow=False):
            rel = Path(dest).relative_to(new_folder)
            problems.append(Message(
                "{name} is already there, and is a different file", name=rel))
        return dest

    for sub in ("assets", DECK_THEME_DIR) if whole_assets else (DECK_THEME_DIR,):
        old_sub = old_folder / sub
        if old_sub.is_dir():
            try:
                shutil.copytree(old_sub, new_folder / sub, dirs_exist_ok=True,
                                copy_function=copy_new)
            except OSError as e:
                problems.append(Message("Could not copy {name}: {error}",
                                        name=f"{sub}/", error=e))
    root = old_folder.resolve()
    for path in referenced_files(text, old_folder):
        rel = path.relative_to(root)
        if whole_assets and rel.parts[0] == "assets":
            continue                    # went with the folder
        dest = new_folder / rel
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            copy_new(str(path), str(dest))
        except OSError as e:
            problems.append(Message("Could not copy {name}: {error}",
                                    name=rel, error=e))
    return problems


def carry_theme(folder: Path, text: str) -> None:
    """
    Keep a copy of the deck's theme in *folder*/theme.

    Only a deck that names its theme in the frontmatter carries one.  A deck
    that does not name one looks however the app it is opened in is set,
    so a copy would be ignored anyway.  A built-in theme ships with every
    copy of Presence, so it needs no copy either.

    If the named theme is installed here, the copy is refreshed from it, so
    edits to the theme travel with the next save.  If it is not installed
    here, the copy already in the bundle is kept: it is the only copy there
    is.  A copy of some other theme, left over from before the deck changed
    themes, is removed.
    """
    meta, _ = parse_frontmatter(text)
    slug = meta.get("theme")
    dest = folder / DECK_THEME_DIR
    carried = None
    if (dest / "theme.json").is_file():
        try:
            carried = load_theme_from_dir(dest).slug
        except Exception:
            carried = None

    source = theme_folder(slug) if slug else None
    if source is None:
        if dest.exists() and carried != slug:
            shutil.rmtree(dest, ignore_errors=True)
        return
    # Beside the bundle's folder and not in it, so it is never packed.
    with tempfile.TemporaryDirectory(prefix=".theme-", dir=folder.parent) as tmp:
        fresh = Path(tmp) / "theme"
        shutil.copytree(source, fresh, symlinks=False)
        swap_folder(fresh, dest, Path(tmp) / "previous")
