"""
prefs.py — the app's presentation settings, with one owner.

Target duration, speaking rate, the presenter's notes size and "Convert on
save" are the app's, not the document's (see "One setting, one home" in
CLAUDE.md).  They used to live as four loose attributes on every
``MainWindow`` — two of them private — which the Preferences dialog and the
presenter wrote into directly.  So a change made in Settings reached the
window that opened Settings and no other: a second window went on timing
slides at the old speaking rate until it was closed and opened again.

Now there is one ``PresentationPrefs`` per application.  Anything that wants
a value reads it here; anything that changes one calls :meth:`update`, which
saves the settings and tells every subscriber, so each window's strip is
re-timed at once.

No GTK here.  Persistence goes through ``session.py`` as before, under the
same keys, so a settings file written by an older Presence reads the same.
"""
from __future__ import annotations

from dataclasses import dataclass, field, fields
from typing import Callable

DEFAULT_TIMER_MINUTES = 0      # no target: the clock counts up
DEFAULT_NOTES_FONT    = 22
DEFAULT_SPEAKING_RATE = 110    # words a minute


@dataclass
class PresentationPrefs:
    """The presentation settings, and who to tell when one changes."""

    timer_minutes:        int  = DEFAULT_TIMER_MINUTES
    auto_convert:         bool = False
    presenter_notes_font: int  = DEFAULT_NOTES_FONT
    speaking_rate:        int  = DEFAULT_SPEAKING_RATE
    # Fade from one stop to the next on the audience screen.  Off: a cut is
    # what a room expects, and the fade is there for those who want it.
    crossfade:            bool = False

    _listeners: list = field(default_factory=list, repr=False, compare=False)

    # ── Reading and writing ───────────────────────────────────────────────────

    @classmethod
    def load(cls) -> "PresentationPrefs":
        """The saved settings, or the defaults where nothing was saved."""
        from .session import load_presentation_prefs
        saved = load_presentation_prefs()
        return cls(**{name: saved[name] for name in cls._names() if name in saved})

    def save(self) -> None:
        from .session import save_presentation_prefs
        save_presentation_prefs(self.as_dict())

    def as_dict(self) -> dict:
        return {name: getattr(self, name) for name in self._names()}

    def update(self, **changes) -> None:
        """
        Change one or more settings, save them, and tell every subscriber.

        A name that is not a setting raises, rather than becoming a new
        attribute that nothing reads — which is how a typo in a handler
        used to look exactly like a setting that did not work.
        """
        unknown = set(changes) - set(self._names())
        if unknown:
            raise AttributeError(f"Not a presentation setting: {sorted(unknown)}")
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

    def subscribe(self, listener: Callable[["PresentationPrefs", set], None]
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
