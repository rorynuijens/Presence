"""
i18n.py — The window's words, in the writer's language.

Every piece of interface text in the GTK frontend goes through ``_()``, or
``ngettext()`` when it counts something.  The translation is looked up the
first time one is called, from the language the environment names
(``LANGUAGE``, ``LC_ALL``, ``LC_MESSAGES``, ``LANG``, as gettext reads
them).  Because it is looked up lazily, a module may translate a string as it
is imported, and nothing has to run first.

Only the window is translated.  ``slides/`` and ``model/`` write English,
which is what the CLI prints.  What they have to tell a person is a
``Message`` (slides/message.py), and ``said()`` is the same sentence in the
writer's language, so the CLI and the window still say the same thing.

The compiled catalogues are found in ``share/locale`` beside where Presence
is installed — ``/app/share/locale`` in the Flatpak, ``<prefix>/share/locale``
after a meson or pip install — or in the folder ``PRESENCE_LOCALEDIR`` names.
"""

from __future__ import annotations

import gettext
import locale
import os
from functools import lru_cache
from pathlib import Path

from .slides.message import Joined, Message

DOMAIN = "presence"


def locale_dir() -> Path | None:
    """The folder holding ``<lang>/LC_MESSAGES/presence.mo``, if one exists."""
    named = os.environ.get("PRESENCE_LOCALEDIR")
    if named:
        return Path(named)
    for folder in Path(__file__).resolve().parents:
        candidate = folder / "share" / "locale"
        if any(candidate.glob(f"*/LC_MESSAGES/{DOMAIN}.mo")):
            return candidate
    return None


@lru_cache(maxsize=1)
def translation() -> gettext.NullTranslations:
    """The catalogue for the environment's language, or English."""
    folder = locale_dir()
    return gettext.translation(
        DOMAIN, localedir=str(folder) if folder else None, fallback=True)


def bind_for_gtk() -> None:
    """
    Tell GTK where the catalogues are, for the text in ``ui/*.blp``.

    GTK looks that text up through the C library's gettext, which knows
    nothing of the catalogue Python has loaded.
    """
    folder = locale_dir()
    if folder is not None:
        locale.bindtextdomain(DOMAIN, str(folder.resolve()))
        locale.bind_textdomain_codeset(DOMAIN, "UTF-8")


def _(message: str) -> str:
    """*message* in the writer's language."""
    return translation().gettext(message)


def ngettext(singular: str, plural: str, n: int) -> str:
    """The form of a counted message that suits *n*, in the writer's language."""
    return translation().ngettext(singular, plural, n)


def said(message: str | BaseException) -> str:
    """
    What the library has to say, in the writer's language.

    *message* is a sentence of its own, or an error it raised with one.  Any
    other text, such as the operating system's reason, stays as it is.
    """
    if isinstance(message, BaseException):
        message = (message.args[0] if message.args
                   and isinstance(message.args[0], Message) else str(message))
    if isinstance(message, (Message, Joined)):
        return message.put(_, ngettext)
    return message
