"""
theme_loader.py — Discover and load Theme objects from the filesystem.

Theme packages are directories containing a theme.json file:

    MyTheme/
    ├── theme.json
    ├── theme.css
    ├── fonts/
    │   └── MyFont-Regular.woff2
    └── assets/

User themes live in $XDG_DATA_HOME/presence/themes/.
Built-in themes are defined in themes.py.
"""

import dataclasses
import json
import logging
import os
import re
import shutil
import tempfile
import threading
import zipfile
from pathlib import Path

log = logging.getLogger(__name__)

from .themes import BUILTIN_THEMES, Theme
from .archive import (THEME_MAX_BYTES, THEME_MAX_ENTRIES, check_archive,
                      has_root_files, top_level_names)


# ── Paths ─────────────────────────────────────────────────────────────────────

def _user_data_dir() -> Path:
    """
    GLib's user data folder, or the same rule followed by hand without it.

    ``presence-cli`` and this library have to run where PyGObject is not
    installed, and this was the one unconditional ``gi`` import in
    ``slides/``.  Where GLib is there it is still asked, so the window and
    the Flatpak (whose ``XDG_DATA_HOME`` is ``~/.var/app/<id>/data``) get
    exactly the folder they always did.
    """
    try:
        from gi.repository import GLib
    except ImportError:
        env = os.environ.get("XDG_DATA_HOME")
        return Path(env) if env else Path.home() / ".local" / "share"
    return Path(GLib.get_user_data_dir())


# The themes folders this process has already made, so asking for the folder
# again costs nothing.  Kept by path because tests point XDG_DATA_HOME
# somewhere new.
_made_dirs: set[Path] = set()


def user_themes_dir() -> Path:
    """
    Return $XDG_DATA_HOME/presence/themes/, making it the first time.

    Every render asks for this folder, so it is made once per process rather
    than checked on every call.  Code that writes into it makes it again
    first, in case it was deleted since.
    """
    d = _user_data_dir() / "presence" / "themes"
    if d not in _made_dirs:
        d.mkdir(parents=True, exist_ok=True)
        _made_dirs.add(d)
    return d


def _subfolders(root: Path | None) -> list[Path]:
    """The folders directly inside *root*; none when it is not there."""
    if root is None:
        return []
    try:
        return [d for d in root.iterdir() if d.is_dir()]
    except OSError:
        return []


def _flatpak_host_themes_dir() -> Path | None:
    """Return the host-side themes dir when running inside a Flatpak sandbox.

    Inside Flatpak, GLib.get_user_data_dir() returns ~/.var/app/<id>/data/,
    not ~/.local/share/.  The manifest grants --filesystem=xdg-data/presence:create
    so the host's ~/.local/share/presence/ is accessible at that same path, but
    GLib never points there.  This helper returns that directory when it exists
    so that themes installed by the non-Flatpak version are also discovered.
    """
    app_data = _user_data_dir()
    if ".var/app/" not in str(app_data):
        return None
    host_themes = Path.home() / ".local" / "share" / "presence" / "themes"
    return host_themes if host_themes.is_dir() else None


def theme_roots(extra_dir: Path | None = None) -> list[Path]:
    """
    Every folder installed themes live in.

    A theme's fonts are loaded straight from its folder, so these folders
    are on the list of places a deck may read from (see sources.py).
    """
    roots = [user_themes_dir(), _flatpak_host_themes_dir(), extra_dir]
    return [r for r in roots if r is not None]


# ── Theme cache ───────────────────────────────────────────────────────────────
# load_all_themes() is cached on what the theme folders hold: every theme
# folder's name and the state of the files a theme is read from (see
# _folders_signature).  A folder's own modification time is not enough,
# because rewriting a file inside a theme folder does not change it.  The
# lock lets the converter's and the thumbnail renderer's threads call
# load_all_themes() at the same time.

_cache_lock    = threading.Lock()
_cached_result: dict | None = None
_cached_signature: tuple       = ()
_cached_extra:  Path | None = None


def file_state(path: Path) -> tuple:
    """When *path* last changed and how big it is; () when it is absent."""
    try:
        st = path.stat()
    except OSError:
        return ()
    return (st.st_mtime_ns, st.st_size)


def theme_fingerprint(theme: Theme) -> tuple:
    """
    The state of every file *theme* is read from: its theme.json, its
    theme.css and each of its fonts.  It changes whenever one of them does,
    so a cache keyed on it never serves a theme as it was before an edit.
    A built-in theme has no files and its fingerprint is ().
    """
    if not theme.source_dir:
        return ()
    folder = Path(theme.source_dir)
    parts = [("theme.json", file_state(folder / "theme.json")),
             ("theme.css", file_state(folder / "theme.css"))]
    fonts = folder / "fonts"
    try:
        names = sorted(f.name for f in fonts.iterdir())
    except OSError:
        names = []
    parts += [(f"fonts/{n}", file_state(fonts / n)) for n in names]
    return tuple(parts)


def _folders_signature(*roots: Path | None) -> tuple:
    """What the theme folders under *roots* hold, as far as loading goes."""
    sig = []
    for root in roots:
        if root is None:
            continue
        try:
            children = sorted(root.iterdir())
        except OSError:
            continue
        for child in children:
            if child.is_dir():
                sig.append((str(child),
                            file_state(child / "theme.json"),
                            file_state(child / "theme.css"),
                            file_state(child / "fonts")))
    return tuple(sig)


def invalidate_theme_cache() -> None:
    """Force the next call to load_all_themes() to re-scan the filesystem.

    Called automatically by install_theme() and uninstall_theme().
    """
    global _cached_result
    with _cache_lock:
        _cached_result = None


# ── Public API ────────────────────────────────────────────────────────────────

def load_all_themes(extra_dir: Path | None = None) -> dict[str, Theme]:
    """
    Return a merged dict of all available themes, keyed by slug.

    Results are cached, and scanned again whenever a file a theme is read
    from changes, a theme folder comes or goes, or extra_dir changes.  Each returned value is
    a distinct Theme instance (via dataclasses.replace) so callers may
    safely mutate it without affecting BUILTIN_THEMES or the cache.

    Thread safety: the cache check is done under the lock.  The expensive
    filesystem scan runs outside the lock (so other threads are not blocked).
    Before writing, we re-check under the lock so that if two threads both
    missed the cache simultaneously, only one scan result is kept and neither
    is discarded silently.
    """
    global _cached_result, _cached_signature, _cached_extra

    current_signature = _folders_signature(user_themes_dir(),
                                       _flatpak_host_themes_dir(), extra_dir)

    # Fast path: return cached copies if still valid
    with _cache_lock:
        if (
            _cached_result is not None
            and _cached_signature == current_signature
            and _cached_extra == extra_dir
        ):
            return {
                slug: dataclasses.replace(t)
                for slug, t in _cached_result.items()
            }

    # ── Build fresh result (outside lock so other threads are not blocked) ────
    result: dict[str, Theme] = {
        slug: dataclasses.replace(t) for slug, t in BUILTIN_THEMES.items()
    }

    user_dirs = _subfolders(user_themes_dir())
    for theme_dir in user_dirs:
        try:
            t = load_theme_from_dir(theme_dir)
            result[t.slug] = t
        except Exception as exc:
            log.warning("Theme loader: skipping '%s': %s", theme_dir.name, exc)

    # A host theme with the same folder name as one of the user's is the
    # same theme seen twice (see _flatpak_host_themes_dir), so it is skipped.
    user_names = {d.name for d in user_dirs}
    host_themes = _flatpak_host_themes_dir()
    if host_themes:
        for theme_dir in _subfolders(host_themes):
            if theme_dir.name not in user_names:
                try:
                    t = load_theme_from_dir(theme_dir)
                    if t.slug not in result:
                        result[t.slug] = t
                except Exception as exc:
                    log.warning("Theme loader: skipping host theme '%s': %s", theme_dir.name, exc)

    if extra_dir and extra_dir.is_dir():
        for theme_dir in extra_dir.iterdir():
            if theme_dir.is_dir():
                try:
                    t = load_theme_from_dir(theme_dir)
                    result[t.slug] = t
                except Exception as exc:
                    log.warning("Theme loader: skipping '%s': %s", theme_dir.name, exc)

    # ── Commit to cache only if no newer result was written while we scanned ──
    with _cache_lock:
        # Re-check: another thread may have written a fresher result already
        if (
            _cached_result is None
            or _cached_signature != current_signature
            or _cached_extra != extra_dir
        ):
            _cached_result = result
            _cached_signature  = current_signature
            _cached_extra  = extra_dir
        else:
            # A concurrent scan finished first; use its (identical) result
            result = _cached_result

    # Return copies so callers cannot mutate the cache entries
    return {slug: dataclasses.replace(t) for slug, t in result.items()}


# A deck can carry its own theme, in a folder of this name beside its
# Markdown.  A .pres bundle gets one when it is saved (see bundle.py).
DECK_THEME_DIR = "theme"


def deck_theme(base_dir: Path | None) -> Theme | None:
    """The theme a deck carries in its own ``theme/`` folder, if it has one."""
    if base_dir is None:
        return None
    folder = base_dir / DECK_THEME_DIR
    if not (folder / "theme.json").is_file():
        return None
    try:
        return load_theme_from_dir(folder)
    except Exception as exc:
        log.warning("Theme loader: skipping the deck's own theme: %s", exc)
        return None


def with_deck_theme(themes: dict[str, Theme],
                    base_dir: Path | None) -> dict[str, Theme]:
    """
    *themes*, plus the theme the deck in *base_dir* carries with it.

    An installed theme of the same name wins, so a deck never overrides a
    theme the writer has installed on purpose.  It only fills a gap: a deck
    sent from another machine renders in its own theme, not a fallback.
    """
    carried = deck_theme(base_dir)
    if carried is not None and carried.slug not in themes:
        themes[carried.slug] = carried
    return themes


def theme_folder(slug: str) -> Path | None:
    """The folder an installed theme lives in, or None (built-in or absent)."""
    for root in theme_roots():
        try:
            children = sorted(root.iterdir())
        except OSError:
            continue
        for child in children:
            if not (child / "theme.json").is_file():
                continue
            try:
                if load_theme_from_dir(child).slug == slug:
                    return child
            except Exception:
                continue
    return None


def load_theme_from_dir(theme_dir: Path) -> Theme:
    """
    Parse a theme package directory and return a Theme object.

    Raises ValueError if theme.json is missing or malformed.
    """
    json_path = theme_dir / "theme.json"
    if not json_path.exists():
        raise ValueError(f"No theme.json in {theme_dir}")

    try:
        data = json.loads(json_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in theme.json: {exc}") from exc

    slug = _slugify(data.get("slug") or data.get("name", theme_dir.name))

    def _callout(key: str, default: tuple) -> tuple:
        v = data.get(key, default)
        if isinstance(v, (list, tuple)) and len(v) == 3:
            return tuple(v)
        return default

    theme = Theme(
        name=        data.get("name",        theme_dir.name),
        slug=        slug,
        author=      data.get("author",      "Unknown"),
        version=     str(data.get("version", "1.0")),
        description= data.get("description", ""),
        bg=          data.get("bg",          "#ffffff"),
        fg=          data.get("fg",          "#1a1a2e"),
        accent=      data.get("accent",      "#ba5d00"),
        accent2=     data.get("accent2",     ""),
        heading_color=data.get("heading_color", ""),
        code_bg=     data.get("code_bg",     "#f0f4f8"),
        title_bg=    data.get("title_bg",    "#1a1a2e"),
        title_fg=    data.get("title_fg",    "#ffffff"),
        title_accent=data.get("title_accent",""),
        body_font=   data.get("body_font",   Theme.body_font),
        heading_font=data.get("heading_font",""),
        mono_font=   data.get("mono_font",   Theme.mono_font),
        base_size=   int(data.get("base_size", 34)),
        pygments_style=data.get("pygments_style", "friendly"),
        callout_tip=    _callout("callout_tip",     Theme.callout_tip),
        callout_info=   _callout("callout_info",    Theme.callout_info),
        callout_warning=_callout("callout_warning", Theme.callout_warning),
        callout_danger= _callout("callout_danger",  Theme.callout_danger),
        # Per-theme callout icons (fixes #99)
        callout_icon_tip=    data.get("callout_icon_tip",     Theme.callout_icon_tip),
        callout_icon_info=   data.get("callout_icon_info",    Theme.callout_icon_info),
        callout_icon_warning=data.get("callout_icon_warning", Theme.callout_icon_warning),
        callout_icon_danger= data.get("callout_icon_danger",  Theme.callout_icon_danger),
    )

    theme.source_dir = str(theme_dir.resolve())

    css_path = theme_dir / "theme.css"
    if css_path.exists():
        theme.custom_css_path = str(css_path.resolve())

    fonts_dir = theme_dir / "fonts"
    if fonts_dir.is_dir():
        theme._font_face_css = _build_font_face_css(fonts_dir)

    return theme


class ThemeExistsError(ValueError):
    """
    A theme with this identifier is already installed.

    Raised by :func:`install_theme` so the caller can ask the writer before
    anything is replaced.  Install again with ``replace=True`` to go ahead.
    """

    def __init__(self, slug: str, name: str) -> None:
        super().__init__(f"A theme called “{name}” is already installed.")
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
        themes_dir = user_themes_dir()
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
            staged = staging / source.name
            shutil.copytree(source, staged)
        else:
            raise ValueError(f"Source must be a directory or .zip file: {source}")

        theme = load_theme_from_dir(staged)
        dest = _destination(theme, staged.name, themes_dir, replace)
        if dest.exists():
            shutil.rmtree(dest)
        staged.replace(dest)
    finally:
        shutil.rmtree(staging, ignore_errors=True)

    invalidate_theme_cache()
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
    json_path.write_text(json.dumps(merged, indent=2, ensure_ascii=False),
                         encoding="utf-8")

    css_path = dest / "theme.css"
    if css.strip():
        css_path.write_text(css, encoding="utf-8")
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
        themes_dir = user_themes_dir()
    themes_dir.mkdir(parents=True, exist_ok=True)
    base = Path(edited.source_dir) if edited and edited.source_dir else None

    in_place = None
    if base is not None and base.parent.resolve() == themes_dir.resolve():
        try:
            if load_theme_from_dir(base).slug == edited.slug:
                in_place = base
        except ValueError:
            pass

    staging = Path(tempfile.mkdtemp(prefix=".theme-save-",
                                    dir=themes_dir.parent))
    try:
        slug = _slugify(str(data.get("slug") or "theme"))
        staged = staging / (in_place.name if in_place else slug)
        stage_theme(staged, data, css, fonts, base)
        if in_place is None:
            return install_theme(staged, themes_dir, replace=True)
        # Swap the folders, so the theme is never missing from the themes
        # folder for longer than one rename.
        old = staging / ".previous"
        in_place.replace(old)
        staged.replace(in_place)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    invalidate_theme_cache()
    return load_theme_from_dir(in_place)


def uninstall_theme(slug: str, themes_dir: Path | None = None) -> None:
    """Remove the theme directory for *slug* from *themes_dir*."""
    if slug in BUILTIN_THEMES:
        raise ValueError(f"Cannot uninstall built-in theme '{slug}'")

    if themes_dir is None:
        themes_dir = user_themes_dir()

    for theme_dir in _subfolders(themes_dir):
        try:
            t = load_theme_from_dir(theme_dir)
            if t.slug == slug:
                shutil.rmtree(theme_dir)
                invalidate_theme_cache()
                return
        except Exception:
            continue

    raise ValueError(f"Theme '{slug}' not found in {themes_dir}")


# ── Internal helpers ──────────────────────────────────────────────────────────

def _installed_slugs(themes_dir: Path) -> dict[str, tuple[Path, str]]:
    """Every theme in *themes_dir*, as slug → (its folder, its name)."""
    found: dict[str, tuple[Path, str]] = {}
    for theme_dir in _subfolders(themes_dir):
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
    raise ValueError("Could not find a free folder name for the theme")


def _stage_zip(source: Path, staging: Path) -> Path:
    """
    Unpack a theme zip into *staging* and return the theme's folder.

    A theme zip holds exactly one folder, with the theme inside it.  A zip
    with several folders, or with loose files at its root, is refused,
    because there is no way to tell which part is the theme, and unpacking
    the rest would scatter files among the other installed themes.
    """
    with zipfile.ZipFile(source, "r") as zf:
        infos = check_archive(zf, max_bytes=THEME_MAX_BYTES,
                              max_entries=THEME_MAX_ENTRIES)
        if not infos:
            raise ValueError("Empty zip file")
        tops = top_level_names(infos)
        if len(tops) != 1 or has_root_files(infos):
            raise ValueError(
                "A theme zip must hold a single folder with the theme "
                "inside it.")
        zf.extractall(staging)
    staged = staging / tops.pop()
    if not staged.is_dir():
        raise ValueError(
            "A theme zip must hold a single folder with the theme inside it.")
    return staged


def _build_font_face_css(fonts_dir: Path) -> str:
    """
    Generate @font-face rules for font files in *fonts_dir*.

    Supported formats: .woff2, .woff, .ttf, .otf

    File naming: FontName-WeightStyle.ext  e.g. MyFont-BoldItalic.woff2
    Combined variant names like "BoldItalic" are parsed by checking for
    known substrings (longest-match first) rather than splitting on
    whitespace, fixing the silent weight=400/style=normal bug (#58).
    """
    # Check for known substrings longest-first to handle combined names
    # like "BoldItalic", "SemiBold", "ExtraLight", etc.
    _WEIGHT_TOKENS = [
        ("extralight", 200), ("extrabold", 800),
        ("semibold", 600),   ("medium", 500),
        ("light", 300),      ("black", 900),
        ("bold", 700),       ("thin", 100),
        ("regular", 400),
    ]
    _STYLE_TOKENS = [("oblique", "oblique"), ("italic", "italic")]

    _fmt_map = {".woff2": "woff2", ".woff": "woff",
                ".ttf": "truetype", ".otf": "opentype"}

    rules = []
    for font_file in sorted(fonts_dir.iterdir()):
        if font_file.suffix.lower() not in _fmt_map:
            continue

        stem  = font_file.stem
        parts = stem.rsplit("-", 1)
        raw_family = parts[0].replace("-", " ") if len(parts) == 2 else stem
        variant    = parts[1].lower() if len(parts) == 2 else "regular"

        # Sanitise the family name: allow only alphanumerics, spaces, and
        # hyphens.  A font file named with quotes, semicolons, or braces
        # would otherwise inject arbitrary CSS into the @font-face block.
        family = re.sub(r"[^a-zA-Z0-9 \-]", "", raw_family).strip()
        if not family:
            family = "UnknownFont"

        weight = 400
        style  = "normal"

        # Longest-match substring search (fixes #58)
        for token, w in _WEIGHT_TOKENS:
            if token in variant:
                weight = w
                break

        for token, s in _STYLE_TOKENS:
            if token in variant:
                style = s
                break

        fmt = _fmt_map[font_file.suffix.lower()]
        url = font_file.resolve().as_uri()

        rules.append(
            f"@font-face {{\n"
            f"  font-family: '{family}';\n"
            f"  font-style: {style};\n"
            f"  font-weight: {weight};\n"
            f"  src: url({url}) format('{fmt}');\n"
            f"}}"
        )

    return "\n".join(rules)


def _slugify(text: str) -> str:
    """Convert a display name to a lowercase filesystem-safe slug."""
    return re.sub(r"[^a-z0-9_-]", "-",
                  text.lower().strip()).strip("-") or "theme"
