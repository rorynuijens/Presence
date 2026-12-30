"""
theme_install.py — Putting themes into the user's themes folder.

Installing one from a folder or a zip, saving one from the theme editor, and
taking one away.  Reading them back is ``theme_loader.py``'s.
"""

import json
import os
import shutil
import stat
import tempfile
from pathlib import Path

from . import limits, theme_loader
from .archive import check_archive, has_root_files, open_zip, top_level_names
from .files import swap_folder, write_file
from .message import Message
from .theme_loader import load_theme_from_dir, slugify, subfolders
from .themes import BUILTIN_THEMES, Theme


class ThemeExistsError(ValueError):
    """
    A theme with this identifier is already installed.

    Raised by :func:`install_theme` so the caller can ask the writer before
    anything is replaced.  Install again with ``replace=True`` to go ahead.
    """

    def __init__(self, slug: str, name: str) -> None:
        super().__init__(Message(
            "A theme called “{name}” is already installed.", name=name))
        self.slug = slug
        self.name = name


def install_theme(source: Path, themes_dir: Path | None = None,
                  replace: bool = False) -> Theme:
    """
    Install a theme from *source* (a folder or a .zip) into *themes_dir*.

    Only a theme with the same identifier (its slug) is ever replaced, and
    only when *replace* is true.  Otherwise :class:`ThemeExistsError` is
    raised and nothing on disk changes.  A different theme that happens to
    use the same folder name is never touched: the new theme gets a folder
    of its own instead.
    """
    if themes_dir is None:
        themes_dir = theme_loader.user_themes_dir()
    themes_dir.mkdir(parents=True, exist_ok=True)

    # Unpack or copy into a staging folder first.  That way we can read the
    # theme's identifier before deciding where it goes, and a theme that
    # turns out to be broken never reaches the themes folder at all.  The
    # staging folder sits beside the themes folder, not inside it, so the
    # loader never sees a half-copied theme.
    staging = Path(tempfile.mkdtemp(prefix=".theme-install-",
                                    dir=themes_dir.parent))
    try:
        if source.suffix.lower() == ".zip":
            staged = _stage_zip(source, staging)
        elif source.is_dir():
            staged = _stage_folder(source, staging)
        else:
            raise ValueError(Message(
                "“{name}” is not a folder or a .zip file", name=source.name))

        theme = load_theme_from_dir(staged)
        dest = _destination(theme, staged.name, themes_dir, replace)
        swap_folder(staged, dest, staging / ".previous")
    finally:
        shutil.rmtree(staging, ignore_errors=True)

    theme_loader.invalidate_theme_cache()
    return load_theme_from_dir(dest)


FONT_SUFFIXES = (".woff2", ".woff", ".ttf", ".otf")


def theme_fonts(theme: Theme) -> list[Path]:
    """The font files in *theme*'s own ``fonts/`` folder, by name."""
    if not theme.source_dir:
        return []
    fonts_dir = Path(theme.source_dir) / "fonts"
    if not fonts_dir.is_dir():
        return []
    return sorted(f for f in fonts_dir.iterdir()
                  if f.is_file() and f.suffix.lower() in FONT_SUFFIXES)


def stage_theme(dest: Path, data: dict, css: str, fonts: list[Path],
                base: Path | None = None) -> None:
    """
    Write a theme package into *dest*, a folder that does not exist yet.

    *base* is the folder the theme was edited from.  The package starts as a
    copy of it, so pictures, licences and anything else a theme author put
    there are kept, and so are any ``theme.json`` keys the editor does not
    know about.  Then *data* is written over ``theme.json``, *css* becomes
    ``theme.css`` (no file when it is blank), and ``fonts/`` holds exactly
    the files in *fonts*.
    """
    if base is not None and base.is_dir():
        shutil.copytree(base, dest, symlinks=True)
    else:
        dest.mkdir(parents=True)

    json_path = dest / "theme.json"
    merged: dict = {}
    if json_path.exists():
        try:
            old = json.loads(json_path.read_text(encoding="utf-8"))
            if isinstance(old, dict):
                merged = old
        except json.JSONDecodeError:
            pass
    merged.update(data)
    write_file(json_path, json.dumps(merged, indent=2, ensure_ascii=False))

    css_path = dest / "theme.css"
    if css.strip():
        write_file(css_path, css)
    else:
        css_path.unlink(missing_ok=True)

    fonts_dir = dest / "fonts"
    wanted = {f.name for f in fonts}
    if fonts_dir.is_dir():
        for f in fonts_dir.iterdir():
            if f.suffix.lower() in FONT_SUFFIXES and f.name not in wanted:
                f.unlink()
    for src in fonts:
        target = fonts_dir / src.name
        if src.exists() and src.resolve() != target.resolve():
            fonts_dir.mkdir(exist_ok=True)
            shutil.copy2(src, target)
    if fonts_dir.is_dir() and not any(fonts_dir.iterdir()):
        fonts_dir.rmdir()


def save_theme(data: dict, css: str, fonts: list[Path],
               edited: Theme | None = None,
               themes_dir: Path | None = None) -> Theme:
    """
    Install the theme the editor describes, and return it as loaded.

    *edited* is the installed theme the editor opened, if any.  When it is
    one of the user's own themes and still the theme in its folder, the
    result goes back into that folder, whatever the identifier is now: a
    renamed theme replaces itself rather than appearing beside the old one.
    Otherwise (a new theme, a copy, a built-in or a theme carried by a deck)
    it is installed like any other, starting from the edited theme's folder
    when there is one.  The caller checks first that the identifier is not
    another theme's.
    """
    if themes_dir is None:
        themes_dir = theme_loader.user_themes_dir()
    themes_dir.mkdir(parents=True, exist_ok=True)
    base = Path(edited.source_dir) if edited and edited.source_dir else None

    in_place = None
    if edited and base is not None and base.parent.resolve() == themes_dir.resolve():
        try:
            if load_theme_from_dir(base).slug == edited.slug:
                in_place = base
        except ValueError:
            pass

    staging = Path(tempfile.mkdtemp(prefix=".theme-save-",
                                    dir=themes_dir.parent))
    try:
        slug = slugify(str(data.get("slug") or "theme"))
        staged = staging / (in_place.name if in_place else slug)
        stage_theme(staged, data, css, fonts, base)
        if in_place is None:
            return install_theme(staged, themes_dir, replace=True)
        swap_folder(staged, in_place, staging / ".previous")
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    theme_loader.invalidate_theme_cache()
    return load_theme_from_dir(in_place)


def uninstall_theme(slug: str, themes_dir: Path | None = None) -> None:
    """
    Remove the theme directory for *slug* from *themes_dir*.

    It is moved aside whole before anything is deleted, so a folder that
    cannot go raises OSError and stays as it was.
    """
    if slug in BUILTIN_THEMES:
        raise ValueError(Message("Cannot uninstall built-in theme '{name}'",
                                 name=slug))

    if themes_dir is None:
        themes_dir = theme_loader.user_themes_dir()

    for theme_dir in subfolders(themes_dir):
        try:
            theme = load_theme_from_dir(theme_dir)
        except Exception:
            continue
        if theme.slug == slug:
            _remove_folder(theme_dir, theme.name, themes_dir.parent)
            theme_loader.invalidate_theme_cache()
            return

    if (theme_loader.CITY_THEMES_DIR / slug).is_dir():
        raise ValueError(Message("Cannot uninstall built-in theme '{name}'",
                                 name=slug))
    raise ValueError(Message("Theme '{name}' not found in {folder}",
                             name=slug, folder=themes_dir))


# ── Internal helpers ──────────────────────────────────────────────────────────

def _installed_slugs(themes_dir: Path) -> dict[str, tuple[Path, str]]:
    """Every theme in *themes_dir*, as slug → (its folder, its name)."""
    found: dict[str, tuple[Path, str]] = {}
    for theme_dir in subfolders(themes_dir):
        try:
            t = load_theme_from_dir(theme_dir)
        except Exception:
            continue
        found.setdefault(t.slug, (theme_dir, t.name))
    return found


def _destination(theme: Theme, folder: str, themes_dir: Path,
                 replace: bool) -> Path:
    """
    The folder *theme* should be installed into.

    If a theme with the same identifier is installed, that is its folder,
    and the writer has to have said yes (*replace*).  Otherwise it is the
    folder name the theme came with, unless another theme is already using
    that name; then it gets a new name, so the other theme is left alone.
    """
    installed = _installed_slugs(themes_dir)
    if theme.slug in installed:
        existing, name = installed[theme.slug]
        if not replace:
            raise ThemeExistsError(theme.slug, name)
        return existing
    taken = {d.name for d in themes_dir.iterdir()}
    for candidate in [folder, theme.slug] + [
            f"{theme.slug}-{n}" for n in range(2, 1000)]:
        if candidate not in taken:
            return themes_dir / candidate
    raise ValueError(Message("Could not find a free folder name for the theme"))


def _remove_folder(folder: Path, name: str, beside: Path) -> None:
    """Delete *folder*, by way of a folder of its own in *beside*."""
    try:
        aside = Path(tempfile.mkdtemp(prefix=".theme-remove-", dir=beside))
        try:
            folder.replace(aside / folder.name)
        except OSError:
            aside.rmdir()
            raise
    except OSError as exc:
        raise OSError(Message(
            "“{name}” is still installed, because its folder cannot be "
            "changed: {error}.", name=name, error=exc.strerror)) from exc
    # A folder inside it that is locked would keep its files.
    for parent, folders, _files in os.walk(aside):
        for inner in folders:
            path = Path(parent, inner)
            if not path.is_symlink():
                path.chmod(path.stat().st_mode | stat.S_IRWXU)
    shutil.rmtree(aside, ignore_errors=True)


#: Not part of a theme, and often most of its folder: a clone's history.
_NOT_COPIED = (".git",)


def _stage_folder(source: Path, staging: Path) -> Path:
    """
    Copy the theme folder *source* into *staging* and return the copy.

    Looked at first: the wrong folder may be somebody's whole Documents.
    """
    if not (source / "theme.json").is_file():
        raise ValueError(Message(
            "“{name}” is not a theme: there is no theme.json in it",
            name=source.name))
    entries = size = 0
    # Links are followed, as the copy does.  One that leads back into the
    # folder ends at the most files there may be.
    for parent, folders, files in os.walk(source, followlinks=True):
        folders[:] = [f for f in folders if f not in _NOT_COPIED]
        entries += len(folders) + len(files)
        for name in files:
            try:
                size += Path(parent, name).stat().st_size
            except OSError:
                pass                    # the copy says what is wrong with it
        if entries > limits.THEME.entries or size > limits.THEME.bytes:
            raise ValueError(Message("“{name}” is too big to be a theme",
                                     name=source.name))
    staged = staging / source.name
    try:
        shutil.copytree(source, staged,
                        ignore=shutil.ignore_patterns(*_NOT_COPIED))
    except shutil.Error as exc:         # one line per file that failed
        raise ValueError(Message("“{name}” could not be copied: {error}",
                                 name=source.name,
                                 error=exc.args[0][0][2])) from exc
    return staged


def _stage_zip(source: Path, staging: Path) -> Path:
    """
    Unpack a theme zip into *staging* and return the theme's folder.

    A theme zip holds exactly one folder, with the theme inside it.  A zip
    with several folders, or with loose files at its root, is refused,
    because there is no way to tell which part is the theme, and unpacking
    the rest would scatter files among the other installed themes.
    """
    with open_zip(source) as zf:
        infos = check_archive(zf, limits.THEME)
        if not infos:
            raise ValueError(Message("Empty zip file"))
        tops = top_level_names(infos)
        if len(tops) != 1 or has_root_files(infos):
            raise ValueError(Message(
                "A theme zip must hold a single folder with the theme inside "
                "it."))
        zf.extractall(staging)
    staged = staging / tops.pop()
    if not staged.is_dir():
        raise ValueError(Message(
                "A theme zip must hold a single folder with the theme inside "
                "it."))
    return staged
