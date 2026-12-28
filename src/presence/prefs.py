"""
prefs.py — the app's settings, each with one owner.

``PresentationPrefs`` holds talk length, speaking rate, the presenter's notes
size, the crossfade and building on every save.  ``EditorPrefs`` holds how the
editor looks and behaves, and the theme, ratio and logo of every deck that
names none of its own.  They are the app's, not the document's (see
docs/decisions/0027-one-setting-one-home.md), so a change must reach every
window, not just the one it was made in.

There is one of each per application.  Anything that wants a value reads it
there; anything that changes one calls :meth:`Prefs.update`, which saves the
settings and tells every subscriber.  A window that kept its own copy would
save old values over what another window has changed.

No GTK here.  Persistence goes through ``session.py``, under the keys it has
always used, so a settings file written by an older Presence reads the same.
"""
from __future__ import annotations

from dataclasses import dataclass, field, fields
from collections.abc import Callable
from pathlib import Path
from typing import Self

DEFAULT_TIMER_MINUTES = 0      # no target: the clock counts up
DEFAULT_NOTES_FONT    = 22
DEFAULT_SPEAKING_RATE = 110    # words a minute


@dataclass
class Prefs:
    """Settings that are saved together, and who to tell when one changes."""

    _listeners: list = field(default_factory=list, init=False, repr=False,
                             compare=False)

    @staticmethod
    def _read() -> dict:
        raise NotImplementedError

    @staticmethod
    def _write(values: dict) -> None:
        raise NotImplementedError

    # ── Reading and writing ───────────────────────────────────────────────────

    @classmethod
    def load(cls) -> Self:
        """The saved settings, or the defaults where nothing was saved."""
        saved = cls._read()
        return cls(**{name: saved[name] for name in cls._names() if name in saved})

    def save(self) -> None:
        self._write(self.as_dict())

    def as_dict(self) -> dict:
        return {name: getattr(self, name) for name in self._names()}

    def update(self, **changes) -> None:
        """
        Change one or more settings, save them, and tell every subscriber.

        A name that is not a setting raises, rather than becoming a new
        attribute that nothing reads, so a typo in a handler cannot look
        like a setting that does not work.
        """
        unknown = set(changes) - set(self._names())
        if unknown:
            raise AttributeError(
                f"Not in {type(self).__name__}: {sorted(unknown)}")
        changed = {name: value for name, value in changes.items()
                   if getattr(self, name) != value}
        if not changed:
            return
        for name, value in changed.items():
            setattr(self, name, value)
        self.save()
        for listener in list(self._listeners):
            listener(self, set(changed))

    # ── Being told ────────────────────────────────────────────────────────────

    def subscribe(self, listener: Callable[[Self, set], None]
                  ) -> Callable[[], None]:
        """
        Call *listener(prefs, changed_names)* after every change.

        Returns the function that unsubscribes it.  A window must call it
        when it closes, because the prefs outlive every window and would
        otherwise keep a closed one alive.
        """
        self._listeners.append(listener)

        def unsubscribe() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)
        return unsubscribe

    @classmethod
    def _names(cls) -> list[str]:
        return [f.name for f in fields(cls) if not f.name.startswith("_")]


@dataclass
class PresentationPrefs(Prefs):
    """The settings for giving a talk, and for building its PDF."""

    timer_minutes:        int  = DEFAULT_TIMER_MINUTES
    auto_convert:         bool = False
    presenter_notes_font: int  = DEFAULT_NOTES_FONT
    speaking_rate:        int  = DEFAULT_SPEAKING_RATE
    # Fade from one stop to the next on the audience screen.  Off: a cut is
    # what a room expects, and the fade is there for those who want it.
    crossfade:            bool = False

    @staticmethod
    def _read() -> dict:
        from .session import load_presentation_prefs
        return load_presentation_prefs()

    @staticmethod
    def _write(values: dict) -> None:
        from .session import save_presentation_prefs
        save_presentation_prefs(values)


@dataclass
class EditorPrefs(Prefs):
    """The editor's settings, and the look of a deck that names none."""

    theme:            str   = "light"
    ratio:            str   = "16:9"
    logo:             str   = ""        # a path, or empty for no logo
    logo_scale:       float = 1.0
    font_size:        int   = 13
    line_length:      int   = 64
    syntax_highlight: bool  = True
    line_numbers:     bool  = True
    highlight_line:   bool  = True
    auto_indent:      bool  = True
    spaces_tabs:      bool  = True
    # How the next window opens.  Each window has its own: it is a mode.
    focus_mode:       bool  = False

    @property
    def logo_path(self) -> Path | None:
        return Path(self.logo) if self.logo else None

    @staticmethod
    def _read() -> dict:
        from .session import load_editor_prefs
        return load_editor_prefs()

    @staticmethod
    def _write(values: dict) -> None:
        from .session import save_editor_prefs
        save_editor_prefs(values)
