"""
session.py — Persist simple session state between launches.

Stores a JSON file at:
    $XDG_CONFIG_HOME/presence/session.json

All writes are atomic (see slides/files.py) and protected by a
per-process lock so that multiple windows cannot corrupt each other's
session data.
"""

import json
import logging
import os
import threading
import time
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from .slides.files import write_file
from .slides.rehearsal import Rehearsal

log = logging.getLogger(__name__)

# Process-level lock for all session reads and writes.
# This serialises concurrent access from multiple MainWindow instances
# within the same process, eliminating the TOCTOU race.
_session_lock = threading.Lock()


def _config_dir() -> Path:
    try:
        from gi.repository import GLib
        return Path(GLib.get_user_config_dir()) / "presence"
    except Exception:
        base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
        return Path(base) / "presence"


def _data_dir() -> Path:
    try:
        from gi.repository import GLib
        return Path(GLib.get_user_data_dir()) / "presence"
    except Exception:
        base = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
        return Path(base) / "presence"


def _session_file() -> Path:
    return _config_dir() / "session.json"


_MAX_RECENT = 10   # maximum number of recent files to persist


# ── The first launch ──────────────────────────────────────────────────────────

def note_launch() -> None:
    """
    Remember, on a computer Presence has not run on, that the guide is due.

    Called before anything else is saved, because a first launch is known by
    there being no session file.  Someone who already used Presence has one,
    and is not shown the guide.
    """
    if not _session_file().exists():
        _update({"guide_due": True})


def take_guide_due() -> bool:
    """Whether to open the guide now.  Says yes once."""
    if not _value(_load_raw(), "guide_due", False):
        return False
    _update({"guide_due": False})
    return True


# ── Window state ──────────────────────────────────────────────────────────────

def save_window_state(state: dict) -> None:
    _update({
        "window_width":        int(state.get("width",              1400)),
        "window_height":       int(state.get("height",             860)),
        "window_maximized":    bool(state.get("maximized",         False)),
        "window_theme_panel":  bool(state.get("theme_panel_visible", False)),
        "window_thumb_size":   int(state.get("thumbnail_size",     320)),
    })


def load_window_state() -> dict:
    data = _load_raw()
    return {
        "width":               _value(data, "window_width",       1400),
        "height":              _value(data, "window_height",      860),
        "maximized":           _value(data, "window_maximized",   False),
        "theme_panel_visible": _value(data, "window_theme_panel", False),
        "thumbnail_size":      _value(data, "window_thumb_size",  320),
    }


# ── Editor preferences ────────────────────────────────────────────────────────

# Written by EditorPrefs alone (prefs.py), whose names these are.
_EDITOR_KEY_MAP: dict[str, str] = {
    "theme":            "editor_theme",
    "ratio":            "editor_ratio",
    "logo":             "editor_logo",
    "logo_scale":       "editor_logo_scale",
    "font_size":        "editor_font_size",
    "syntax_highlight": "editor_syntax_highlight",
    "line_numbers":     "editor_line_numbers",
    "highlight_line":   "editor_highlight_line",
    "auto_indent":      "editor_auto_indent",
    "spaces_tabs":      "editor_spaces_tabs",
    "line_length":      "editor_line_length",
    "focus_mode":       "editor_focus_mode",
}


def save_editor_prefs(prefs: dict) -> None:
    _update({_EDITOR_KEY_MAP[k]: v for k, v in prefs.items() if k in _EDITOR_KEY_MAP})


_EDITOR_DEFAULTS: dict[str, Any] = {
    "theme":            "light",
    "ratio":            "16:9",
    "logo":             "",
    "logo_scale":       1.0,
    "font_size":        13,
    "line_length":      64,
    "syntax_highlight": True,
    "line_numbers":     True,
    "highlight_line":   True,
    "auto_indent":      True,
    "spaces_tabs":      True,
    "focus_mode":       False,
}


def load_editor_prefs() -> dict:
    data = _load_raw()
    return {name: _value(data, _EDITOR_KEY_MAP[name], default)
            for name, default in _EDITOR_DEFAULTS.items()}


# ── Recent files ──────────────────────────────────────────────────────────────

def save_recent_file(path: Path) -> None:
    p = str(Path(path).resolve())

    def changed(data: dict) -> dict:
        recents = [p, *(r for r in _recents(data) if r != p)]
        return {"recent_files": recents[:_MAX_RECENT]}
    _change(changed)


def load_recent_files() -> list[str]:
    """
    Return recent file paths that are absolute and still exist on disk.
    A single existence check here avoids the TOCTOU inconsistency where
    _rebuild_recent_menu did a second Path.exists() call after this one.
    """
    return [r for r in _recents(_load_raw())
            if Path(r).is_absolute() and _exists(Path(r))][:_MAX_RECENT]


def _recents(data: dict) -> list[str]:
    """The recent files *data* names, whatever else is in the list."""
    found = data.get("recent_files")
    return [r for r in found if isinstance(r, str)] if isinstance(found, list) else []


def _exists(path: Path) -> bool:
    try:
        return path.exists()
    except (OSError, ValueError):       # too long, or not a path at all
        return False


# ── Web sites a deck may load from ────────────────────────────────────────────

_MAX_WEB_DECKS = 200   # decks whose answer is kept; the oldest go first


def save_allowed_sites(path: Path, sites: Iterable[str]) -> None:
    """Remember that the deck at *path* may load pictures from *sites*."""
    p = str(Path(path).resolve())

    def changed(data: dict) -> dict:
        decks = {k: v for k, v in _web_decks(data).items() if k != p}
        decks[p] = sorted(sites)
        return {"web_sites": dict(list(decks.items())[-_MAX_WEB_DECKS:])}
    _change(changed)


def load_allowed_sites(path: Path) -> frozenset[str]:
    """The sites the deck at *path* was allowed; none if nobody was asked."""
    sites = _web_decks(_load_raw()).get(str(Path(path).resolve()))
    if not isinstance(sites, list):
        return frozenset()
    return frozenset(site for site in sites if isinstance(site, str))


def _web_decks(data: dict) -> dict:
    found = data.get("web_sites")
    return found if isinstance(found, dict) else {}


# ── Recovery ──────────────────────────────────────────────────────────────────

def persist_logo(src: Path) -> Path:
    """
    Copy *src* into the app's data folder and return the copy's path.

    A logo chosen through the portal may be out of reach the next time the
    app runs, so Presence keeps its own copy.

    Each picture has a folder of its own, named after what is in it.  Two
    logos called ``logo.png`` are then two files, and choosing the second is
    a change every window is told of.
    """
    import hashlib
    data = src.read_bytes()
    digest = hashlib.sha256(data).hexdigest()[:16]
    dest = _logo_dir() / digest / src.name
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        write_file(dest, data)
    return dest


def _logo_dir() -> Path:
    return _data_dir() / "logo"


def recovery_dir() -> Path:
    return _data_dir() / "recovery"


def pasted_dir() -> Path:
    """
    Where a picture pasted into an unsaved draft waits.

    The draft has no folder of its own yet.  Its first save copies the
    picture into assets/, and the sweep below clears out what is left,
    on the same schedule as the drafts that point at these pictures.
    """
    return _data_dir() / "pasted"


def rehearsal_path_for(document: Path) -> Path:
    """
    Where the rehearsal timings of *document* are kept.

    Beside the app's other data rather than beside the deck: a timing is
    the speaker's, measured on their machine, and writing a file into the
    writer's folder that nobody asked for is the kind of surprise
    "A build writes the PDF and nothing else beside it" was about.
    """
    import hashlib
    digest = hashlib.sha256(str(document.resolve()).encode()).hexdigest()[:16]
    return _rehearsal_dir() / f"{document.stem[:40]}_{digest}.json"


def _rehearsal_dir() -> Path:
    return _data_dir() / "rehearsals"


def recovery_path_for(original: Path) -> Path:
    """
    Return a collision-resistant recovery path for *original*.

    Uses SHA-256 (truncated) instead of SHA-1.
    """
    import hashlib
    digest = hashlib.sha256(str(original.resolve()).encode()).hexdigest()[:16]
    safe_name = original.stem[:40]
    return recovery_dir() / f"{safe_name}_{digest}.md"


def delete_recovery_file(original: Path) -> None:
    """
    Delete the recovery file for *original* if it exists.

    Called by _save() after a successful write so orphaned recovery files
    do not accumulate on disk.
    """
    try:
        recovery_path_for(original).unlink(missing_ok=True)
    except OSError:
        pass


def newest_autosave() -> float:
    """When the newest autosave on disk was written, or 0 if there is none."""
    newest = 0.0
    for entry in recovery_dir().glob("*.md"):
        try:
            newest = max(newest, entry.stat().st_mtime)
        except OSError:
            continue                    # it went just now
    return newest


# ── Drafts that were never given a name ───────────────────────────────────────
#
# A document with no path has no recovery *key*: recovery_path_for() hashes
# the path, and there is none.  Every unsaved draft therefore autosaved to one
# shared "untitled.md", which nothing ever read back — the autosave ran every
# thirty seconds, said "Autosaved", and wrote a file that could only be found
# by hand, and only until the next unsaved draft overwrote it.  So a draft
# gets a token of its own instead, and something looks for the leftovers.

_UNTITLED_STEM = "untitled"


def untitled_recovery_path(token: str) -> Path:
    """
    Where a document that has no path of its own autosaves.

    *token* belongs to the draft for as long as it is open, so two windows'
    unsaved drafts never overwrite each other, and a new draft never
    replaces the one the last session left behind.
    """
    return recovery_dir() / f"{_UNTITLED_STEM}-{token}.md"


def is_untitled_recovery(path: Path) -> bool:
    """True for a draft file this module wrote, old single-slot name included."""
    if path.suffix != ".md":
        return False
    stem = path.stem
    return stem == _UNTITLED_STEM or stem.startswith(_UNTITLED_STEM + "-")


def list_untitled_recoveries() -> list[Path]:
    """
    Drafts left behind that were never saved anywhere, newest first.

    Empty files are skipped: an autosave only runs on a modified buffer, but
    an empty one is nothing to offer back.  The pre-token ``untitled.md`` is
    included, so a draft stranded by the old scheme is still recoverable.
    """
    try:
        entries = list(recovery_dir().iterdir())
    except OSError:
        return []
    found = []
    for entry in entries:
        # Each file is read once, here: a draft can be deleted by another
        # window between this loop and the sort, and the sort must not ask.
        try:
            if not (entry.is_file() and is_untitled_recovery(entry)):
                continue
            st = entry.stat()
        except OSError:
            continue
        if st.st_size > 0:
            found.append((st.st_mtime, entry))
    found.sort(key=lambda item: item[0], reverse=True)
    return [entry for _mtime, entry in found]


def delete_untitled_recovery(token: str) -> None:
    """Drop a draft's recovery file — it has a home now, or is not wanted."""
    try:
        untitled_recovery_path(token).unlink(missing_ok=True)
    except OSError:
        pass


# How long an abandoned recovery file is kept.  A recovery file is a safety
# net for a session that ended badly, not an archive: one belonging to a
# document still being edited has its mtime bumped by every autosave, so only
# a genuinely abandoned draft ever reaches this age.
RECOVERY_MAX_AGE_DAYS = 30


def prune_recovery_files(max_age_days: int = RECOVERY_MAX_AGE_DAYS) -> list[Path]:
    """
    Delete recovery files nothing has touched in *max_age_days*.

    Nothing ever swept this directory.  ``delete_recovery_file()`` only
    unlinks the name the *current* hashing scheme produces, so a draft whose
    document was renamed or deleted, or written under the older SHA-1 scheme
    that #66 replaced, stayed on disk for good — as did every unsaved draft,
    which had no owner to delete it.  Pictures pasted into drafts are swept
    with them, but for those a draft that stays still shows (#96).  Returns
    what it removed, for the log.
    """
    cutoff  = time.time() - max_age_days * 86400
    removed: list[Path] = []
    # The drafts go first, so that only those that stay speak for a picture.
    for folder in (recovery_dir(), pasted_dir()):
        try:
            entries = list(folder.iterdir())
            drafts = _drafts_left() if folder == pasted_dir() else ""
        except OSError:                 # a draft that cannot be read: keep all
            continue
        for entry in entries:
            if entry.name not in drafts:
                _remove_if_older(entry, cutoff, removed)
    return removed


def _drafts_left() -> str:
    """The words of every recovery file there is, one after the other."""
    try:
        kept = list(recovery_dir().glob("*.md"))
    except OSError:
        kept = []
    return unquote("\n".join(
        draft.read_text(encoding="utf-8", errors="replace") for draft in kept))


def _remove_if_older(entry: Path, cutoff: float, removed: list[Path]) -> None:
    try:
        if entry.is_file() and entry.stat().st_mtime < cutoff:
            entry.unlink()
            removed.append(entry)
    except OSError:
        pass


# How long the times of a rehearsal are kept when nobody can say whether the
# deck still exists.  Some talks are given once a year.
REHEARSAL_MAX_AGE_DAYS = 400


def prune_logos(max_age_days: int = RECOVERY_MAX_AGE_DAYS) -> list[Path]:
    """
    Delete Presence's copies of logos that have not been the logo in
    *max_age_days*.  Returns what it removed.

    The one in use has its date renewed here, so a logo's age is how long ago
    another took its place, not how long ago it was chosen.
    """
    in_use = load_editor_prefs()["logo"]
    cutoff = time.time() - max_age_days * 86400
    removed: list[Path] = []
    for logo in _logo_dir().glob("*/*"):
        try:
            if str(logo) == in_use:
                os.utime(logo)
            elif logo.stat().st_mtime < cutoff:
                logo.unlink()
                removed.append(logo)
                logo.parent.rmdir()
        except OSError:
            continue
    return removed


def prune_rehearsals(max_age_days: int = RECOVERY_MAX_AGE_DAYS,
                     unsure_days: int = REHEARSAL_MAX_AGE_DAYS) -> list[Path]:
    """
    Delete the rehearsal times of decks that are gone.  Returns what it removed.

    A deck is gone when its folder is there and it is not.  Without its
    folder it may be on a disk that is not plugged in, and times from before
    1.32 do not say whose they are; those stay for *unsure_days*.  Either is
    counted from the last time the deck was open.
    """
    now = time.time()
    removed: list[Path] = []
    for entry in _rehearsal_dir().glob("*.json"):
        try:
            age = (now - entry.stat().st_mtime) / 86400
            if age <= max_age_days:
                continue
            found = Rehearsal.read(entry)
            deck = Path(found.deck) if found and found.deck else None
            if deck is not None and deck.exists():
                continue
            if age > unsure_days or (deck is not None and deck.parent.is_dir()):
                entry.unlink()
                removed.append(entry)
        except (OSError, ValueError):
            continue
    return removed


# ── Presentation preferences ──────────────────────────────────────────────────

def save_presentation_prefs(prefs: dict) -> None:
    """Persist presentation-level preferences (timer target, auto-convert)."""
    _update({
        "pres_timer_minutes":      int(prefs.get("timer_minutes",        0)),
        "pres_auto_convert":       bool(prefs.get("auto_convert",        False)),
        "pres_notes_font":         int(prefs.get("presenter_notes_font", 22)),
        "pres_speaking_rate":      int(prefs.get("speaking_rate",        110)),
        "pres_crossfade":          bool(prefs.get("crossfade",           False)),
    })


def load_presentation_prefs() -> dict:
    """Return presentation preferences with safe defaults."""
    data = _load_raw()
    return {
        # 0 = no target (count-up only)
        "timer_minutes":        _value(data, "pres_timer_minutes", 0),
        "auto_convert":         _value(data, "pres_auto_convert",  False),
        "presenter_notes_font": _value(data, "pres_notes_font",    22),
        "speaking_rate":        _value(data, "pres_speaking_rate", 110),
        "crossfade":            _value(data, "pres_crossfade",     False),
    }


# ── Internal helpers ──────────────────────────────────────────────────────────

def _value(data: dict, key: str, default: Any) -> Any:
    """
    The setting *key*, or *default* when it is missing or damaged.

    Each value is judged on its own, so one bad one does not reset the rest.
    A whole number may serve as a fraction; nothing else changes type.
    """
    value = data.get(key, default)
    if isinstance(default, float) and type(value) is int:
        value = float(value) if abs(value) < _MAX_NUMBER else default
    if type(value) is not type(default):
        return default
    # Python reads "Infinity" and numbers of any size; GTK takes 32 bits.
    if isinstance(value, (int, float)) and not abs(value) < _MAX_NUMBER:
        return default
    return value


_MAX_NUMBER = 2 ** 31


def _load_raw() -> dict:
    with _session_lock:
        return _load_raw_unlocked()


def _damaged_file() -> Path:
    """Where a session file that cannot be read is put aside."""
    return _config_dir() / "session-damaged.json"


def _load_raw_unlocked() -> dict:
    """
    Read session JSON without acquiring the lock (caller must hold it).

    A file that is missing, damaged or not a set of settings reads as none.
    """
    try:
        return _read_unlocked()
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, RecursionError) as e:
        log.warning("The settings could not be read, so the defaults are used: %s", e)
        return {}


def _read_unlocked() -> dict:
    """The session file's contents.  Raises OSError, ValueError, RecursionError."""
    data = json.loads(_session_file().read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("it does not hold a set of settings")
    return data


def _update(changes: dict) -> None:
    """Atomically merge *changes* into the session file (thread-safe)."""
    _change(lambda _data: changes)


def _change(changes: Callable[[dict], dict]) -> None:
    """
    Merge what *changes* makes of the settings into them (thread-safe).

    Settings that are damaged are put aside first, because what is written
    here would take their place, and most of such a file can often still be
    read by a person.  Settings that cannot be read for any other reason, or
    not put aside, are left alone, and nothing is saved.
    """
    with _session_lock:
        try:
            try:
                data = _read_unlocked()
            except FileNotFoundError:
                data = {}
            except (ValueError, RecursionError) as e:
                os.replace(_session_file(), _damaged_file())
                log.warning("The settings were damaged, and are now in %s: %s",
                            _damaged_file(), e)
                data = {}
            _config_dir().mkdir(parents=True, exist_ok=True)
            # Sliders save as they move, so this does not wait for the disk.
            write_file(_session_file(), json.dumps(data | changes(data), indent=2),
                       sync=False)
        except OSError as e:
            log.warning("The settings could not be saved: %s", e)
