"""
carried_theme.py — Offering to install the theme a bundle brought with it.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from .i18n import _, said
from .slides import bundle
from .slides.theme_install import ThemeExistsError, install_theme
from .slides.theme_loader import deck_theme, load_all_themes

if TYPE_CHECKING:
    from .document_controller import DocumentHost


def offer_carried_theme(window: DocumentHost, folder: Path) -> None:
    """
    Offer to install the theme the deck in *folder* carries, if it is new.

    Nothing has to happen for the deck to look right: it renders in its own
    copy either way (see theme_loader.with_deck_theme).  Installing only
    makes the theme available to other decks, so this is a toast with a
    button rather than a question the writer must answer.
    """
    carried = deck_theme(folder)
    if carried is None or carried.slug in load_all_themes():
        return
    window.show_toast(
        _("This deck uses its own theme, “{name}”").format(name=carried.name),
        timeout=10, button=_("Install"),
        on_button=lambda: _install(window, folder))


def _install(window: DocumentHost, folder: Path) -> None:
    try:
        theme = install_theme(folder / bundle.DECK_THEME_DIR)
    except ThemeExistsError as e:
        window.show_toast(said(e))
        return
    except (ValueError, OSError) as e:
        window.show_error(
            _("Could not install the theme: {error}").format(
                error=said(e)))
        return
    window.panels.refresh_themes()
    window.show_toast(_("Theme “{name}” installed").format(name=theme.name))
