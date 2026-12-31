"""
theme_loader.py — Discover and load Theme objects from the filesystem.

Theme packages are directories containing a theme.json file:

    MyTheme/
    ├── theme.json
    ├── theme.css
    ├── fonts/
    │   └── MyFont-Regular.woff2
    └── assets/

User themes live in $XDG_DATA_HOME/presence/themes/; theme_install.py puts
them there.
Light and Dark are defined in themes.py.  The city themes come with Presence
as packages, in CITY_THEMES_DIR, and give way to a user's theme of that name.
"""

import dataclasses
import hashlib
import json
import logging
import os
import re
import threading
import unicodedata
from pathlib import Path

log = logging.getLogger(__name__)

from .message import Message
from .themes import BUILTIN_THEMES, Theme


# ── Paths ─────────────────────────────────────────────────────────────────────

#: The theme packages that come with Presence.  Never written to.
CITY_THEMES_DIR = Path(__file__).resolve().parent.parent / "city_themes"


def comes_with_presence(theme: Theme) -> bool:
    """Whether *theme* is part of the app, so it can be copied but not changed."""
    if not theme.source_dir:
        return theme.slug in BUILTIN_THEMES
    return Path(theme.source_dir).parent == CITY_THEMES_DIR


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


def subfolders(root: Path | None) -> list[Path]:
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
    roots = [user_themes_dir(), _flatpak_host_themes_dir(), extra_dir,
             CITY_THEMES_DIR]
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

    Called by theme_install.py whenever it changes the themes folder.
    """
    global _cached_result
    with _cache_lock:
        _cached_result = None


# ── Public API ────────────────────────────────────────────────────────────────

def load_all_themes(extra_dir: Path | None = None) -> dict[str, Theme]:
    """
    Return a merged dict of all available themes, keyed by slug.

    Results are cached, and scanned again whenever a file a theme is read
    from changes, a theme folder comes or goes, or extra_dir changes.  Each
    returned value is a distinct Theme instance (via dataclasses.replace) so callers may
    safely mutate it without affecting BUILTIN_THEMES or the cache.

    Thread safety: the cache check is done under the lock.  The expensive
    filesystem scan runs outside the lock (so other threads are not blocked).
    Before writing, we re-check under the lock so that if two threads both
    missed the cache simultaneously, only one scan result is kept and neither
    is discarded silently.
    """
    global _cached_result, _cached_signature, _cached_extra

    current_signature = _folders_signature(user_themes_dir(),
                                           _flatpak_host_themes_dir(), extra_dir,
                                           CITY_THEMES_DIR)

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

    user_dirs = subfolders(user_themes_dir())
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
        for theme_dir in subfolders(host_themes):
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

    # Last, and only where there is a gap: a city theme somebody has already,
    # perhaps with changes of their own, stays the one their decks use.
    for theme_dir in subfolders(CITY_THEMES_DIR):
        try:
            t = load_theme_from_dir(theme_dir)
            result.setdefault(t.slug, t)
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


#: The keys of theme.json that hold a text, by the name Theme has for them.
_TEXT_FIELDS = (
    "name", "author", "description",
    "bg", "fg", "accent", "accent2", "heading_color", "code_bg",
    "title_bg", "title_fg", "title_accent",
    "body_font", "heading_font", "mono_font", "pygments_style",
    "callout_icon_tip", "callout_icon_info",
    "callout_icon_warning", "callout_icon_danger")
#: And those that hold three colours.
_CALLOUT_FIELDS = ("callout_tip", "callout_info",
                   "callout_warning", "callout_danger")


def _text(data: dict, key: str) -> str:
    """The text *data* has for *key*, "" without one, or ValueError."""
    value = data.get(key)
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError(Message(
            "“{key}” in theme.json has to be a text in quotes", key=key))
    return value


def _base_size(data: dict) -> int:
    size = data.get("base_size")
    try:
        return Theme.base_size if size is None else int(size)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(Message(
            "“base_size” in theme.json has to be a number")) from exc


def load_theme_from_dir(theme_dir: Path) -> Theme:
    """
    Parse a theme package directory and return a Theme object.

    A theme cannot take the place of a built-in one: a package called
    ``light`` is ``light-2`` here, however it came to be installed.

    Raises ValueError if theme.json is missing or malformed.
    """
    json_path = theme_dir / "theme.json"
    if not json_path.exists():
        raise ValueError(Message("No theme.json in {folder}", folder=theme_dir))

    try:
        data = json.loads(json_path.read_text(encoding="utf-8"))
    except UnicodeDecodeError as exc:
        raise ValueError(Message("theme.json is not a text file")) from exc
    except (json.JSONDecodeError, RecursionError) as exc:
        raise ValueError(Message("Invalid JSON in theme.json: {error}",
                                 error=exc)) from exc
    if not isinstance(data, dict):
        raise ValueError(Message(
            "theme.json has to hold a set of named values, between {start} "
            "and {end}", start="{", end="}"))

    texts = {key: _text(data, key) for key in _TEXT_FIELDS
             if data.get(key) is not None}
    callouts = {key: tuple(value) for key in _CALLOUT_FIELDS
                if isinstance(value := data.get(key), list)
                and len(value) == 3 and all(isinstance(v, str) for v in value)}
    theme = Theme(**{
        "name": theme_dir.name, "author": "Unknown", **texts, **callouts,
        "slug": slugify(_text(data, "slug") or texts.get("name", theme_dir.name)),
        "version": str(data.get("version", "1.0")),
        "base_size": _base_size(data),
    })

    if theme.slug in BUILTIN_THEMES:
        if theme.name == BUILTIN_THEMES[theme.slug].name:
            theme.name += " 2"
        theme.slug += "-2"

    theme.source_dir = str(theme_dir.resolve())

    css_path = theme_dir / "theme.css"
    if css_path.exists():
        theme.custom_css_path = str(css_path.resolve())

    fonts_dir = theme_dir / "fonts"
    if fonts_dir.is_dir():
        theme._font_face_css = _build_font_face_css(fonts_dir)

    return theme


# ── Internal helpers ──────────────────────────────────────────────────────────

def _build_font_face_css(fonts_dir: Path) -> str:
    """
    Generate @font-face rules for font files in *fonts_dir*.

    Supported formats: .woff2, .woff, .ttf, .otf

    File naming: FontName-WeightStyle.ext  e.g. MyFont-BoldItalic.woff2
    Combined variant names like "BoldItalic" are parsed by checking for
    known substrings (longest-match first) rather than splitting on
    whitespace, which would read every one as weight 400, normal style.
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

        # Longest-match substring search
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


def slugify(text: str) -> str:
    """Convert a display name to a lowercase filesystem-safe slug."""
    return slug_or_mark(re.sub(r"[^a-z0-9_-]", "-",
                               text.lower().strip()).strip("-"), text)


def slug_or_mark(slug: str, name: str) -> str:
    """
    *slug*, made from *name*, or one of its own when no letter is left in it.

    北京 and 東京 have nothing in them that a slug can hold, so each gets a
    few characters worked out from the name: the same ones every time.
    """
    if re.search(r"[a-z]", slug) or not any(c.isalpha() for c in name):
        return slug or "theme"
    same = unicodedata.normalize("NFC", name.strip().lower())
    return "theme-" + hashlib.sha256(same.encode()).hexdigest()[:8]
