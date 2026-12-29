"""
panel_controller.py — Between the inspector and the document.

The inspector's two pages set things that live in the document: the theme,
the ratio and the logo in its frontmatter, and one picture's placement in
that picture's own tag.  This class writes what the panels say into the
text, and shows the panels what the text says.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Protocol

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from .handlers import Delayed, Weakly, connect
from .i18n import _
from .model import Deck
from .slides.frontmatter import parse_frontmatter, set_frontmatter_string
from .slides.render_context import deck_ratio
from .slides.utils import safe_subpath

if TYPE_CHECKING:                       # imported for the annotations only
    from .build_coordinator import BuildCoordinator
    from .converter import Converter
    from .document_controller import DocumentController
    from .editor import Editor
    from .editor.picture_cursor import Place
    from .inspector import Inspector
    from .prefs import EditorPrefs
    from .settle_clock import SettleClock


class PanelHost(Protocol):
    """What this class needs from the window it belongs to."""

    editor:    Editor
    converter: Converter
    documents: DocumentController
    builds:    BuildCoordinator
    clock:     SettleClock

    def mark_modified(self) -> None: ...
    def show_toast(self, message: str, timeout: int = ...,
                   button: str | None = ..., on_button=...) -> None: ...


class PanelController:
    """Keeps the inspector and the document saying the same thing."""

    #: Pause after the logo slider's last step before the deck is built.
    REST_MS = 600

    def __init__(self, window: PanelHost) -> None:
        self._win = window
        self._inspector: Inspector | None = None
        self._toggle: Gtk.ToggleButton | None = None
        # What the inspector is currently showing, so a keystroke that
        # changes neither does not restart its thumbnail render.
        self._shown_theme: str = ""
        self._shown_ratio: str = ""
        # The logo the panel shows, so a settle that did not move it does
        # not redraw the row.  A sentinel, because None means "no logo".
        self._shown_logo: Path | None | object = object()
        # Where the picture is that the inspector's image context was opened
        # on, so the panel writes back to the picture it is showing rather
        # than to whichever one the cursor has since wandered onto.
        self._image_place: Place | None = None
        # The build that waits for the logo slider to rest.
        self._rested = Delayed(self.REST_MS, self._build_at_rest)

    def attach(self, inspector: Inspector, toggle: Gtk.ToggleButton) -> None:
        """Take the inspector and the header button that shows and hides it."""
        self._inspector = inspector
        self._toggle    = toggle
        theme_panel = inspector.theme_panel
        connect(theme_panel, "rebuild-needed", self._on_rebuild_needed)
        connect(theme_panel, "logo-size-changed", self._on_logo_size_changed)
        theme_panel.set_document_handler(Weakly(self.on_choice))
        connect(inspector.image_panel, "attrs-changed", self._on_image_attrs_changed)
        connect(inspector.image_panel, "description-changed",
                self._on_description_changed)
        self._win.editor.set_image_context_callback(
            Weakly(self._on_image_context), Weakly(self._on_image_edited))

    # ── What the document says ────────────────────────────────────────────────

    def sync_to_document(self, deck: Deck) -> None:
        """
        Show the inspector the theme and ratio this document renders at.

        Frontmatter outranks the app's own setting, so a deck carrying
        `theme: berlin` comes out berlin whatever this machine last chose,
        and the panel has to say berlin too.

        Display only: `select_theme()` and `select_ratio()` set the controls
        without touching the converter or emitting, so nothing here starts a
        build.  Both are skipped when the value has not moved, because
        showing a theme re-renders its preview thumbnail.
        """
        meta = deck.meta
        ratio = deck_ratio(meta, self._win.converter.ratio)
        if ratio != self._shown_ratio:
            self._shown_ratio = ratio
            self._inspector.theme_panel.select_ratio(ratio)

        theme = str(meta.get("theme") or self._win.converter.theme)
        if theme != self._shown_theme:
            self._shown_theme = theme
            self._inspector.theme_panel.select_theme(theme)

        # The logo the document renders with, by the converter's rule: the
        # deck's own when it has a `logo:` key, the app's when it does not.
        logo = (self._document_logo(meta) if "logo" in meta
                else self._win.converter.logo_path)
        if logo != self._shown_logo:
            self._shown_logo = logo
            self._inspector.theme_panel.show_logo(logo)

    def on_app_look(self, prefs: EditorPrefs, changed: set[str]) -> None:
        """
        The app's theme, ratio or logo has *changed*, perhaps in another window.

        A deck that names its own is not affected.  Any other is shown the new
        way, and its PDF is out of date.  Building that is for the window the
        choice was made in, or for whoever wants this one.
        """
        if not changed & {"theme", "ratio", "logo", "logo_scale"}:
            return
        converter = self._win.converter
        converter.theme, converter.ratio = prefs.theme, prefs.ratio
        converter.logo_path  = prefs.logo_path
        converter.logo_scale = prefs.logo_scale
        self._inspector.theme_panel.show_logo_scale(prefs.logo_scale)
        deck = self._win.clock.deck
        self.sync_to_document(deck)
        if deck.text:                   # not behind the welcome page
            self._win.builds.update_chip()
            self._win.clock.request_render_soon()

    def _document_logo(self, meta: dict) -> Path | None:
        """The picture a deck's `logo:` names, if it is in the deck's folder."""
        base = self._win.documents.base_dir
        if not meta.get("logo") or base is None:
            return None
        return safe_subpath(base, str(meta["logo"])) or None

    def refresh_themes(self) -> None:
        """
        Re-read the installed themes into the inspector's theme list.

        The deck may name one that was not installed until now.
        """
        self._inspector.theme_panel.refresh_themes()
        self._shown_theme = ""
        self.sync_to_document(self._win.clock.deck)

    # ── What the panels say ───────────────────────────────────────────────────

    def on_choice(self, key: str, value) -> bool:
        """
        The writer chose the theme, ratio or logo in the panel.

        A deck that names its own outranks the app's setting, so there the
        choice is written into the deck, and stays with it.  Returns False
        for a deck that names none: the panel then changes the app's setting,
        because adding keys nobody asked for would be worse.
        """
        if key == "logo":
            return self.on_logo(value)
        if key == "theme":
            self._shown_theme = value
        else:
            self._shown_ratio = value
        meta, _body = parse_frontmatter(self._win.editor.get_text())
        if key not in meta:
            return False
        self._sync_frontmatter_key(key, value)
        return True

    def on_logo(self, path: Path | None) -> bool:
        """
        The writer chose a logo in the panel, or removed it (*path* None).

        A deck with a `logo:` key renders that and nothing else, so the
        choice goes into the key, as the theme and ratio do: the picture is
        copied into the deck's `assets/` folder, the only place the key may
        point.  Returns False for a deck without the key, which leaves the
        choice to the panel as the app's own logo.
        """
        meta, _body = parse_frontmatter(self._win.editor.get_text())
        if "logo" not in meta:
            return False
        if path is None:
            value = ""
        else:
            value = self._win.editor.copy_into_assets(path)
            if value is None:
                self._win.show_toast(_("Save the deck first, so its logo has a "
                                "folder to go in"))
                return True
        self._sync_frontmatter_key("logo", value)
        meta, _body = parse_frontmatter(self._win.editor.get_text())
        self._shown_logo = self._document_logo(meta)
        self._inspector.theme_panel.show_logo(self._shown_logo)
        return True

    def _on_image_context(self, attrs, description: str,
                          place: Place | None) -> None:
        """
        The writer clicked a picture, or clicked off one.

        Clicking a picture opens the inspector on it — the panel is where a
        picture's settings live, so a click that did nothing while the panel
        happened to be closed would leave the writer with no way to find out
        that they exist.  Moving *off* a picture only ever switches an
        already-open panel back to the deck: typing must never make a panel
        appear.
        """
        if attrs is None:
            self._image_place = None
            if self._toggle.get_active():
                self._inspector.show_slide_context()
            return

        self._image_place = place
        if not self._toggle.get_active():
            self._toggle.set_active(True)
        self._inspector.show_image_context(attrs, description)

    def _on_image_edited(self, attrs: dict, description: str) -> None:
        """The tag of the picture the panel is on was changed in the text."""
        self._inspector.image_panel.select_attrs(attrs, description)

    def _on_description_changed(self, _panel, words: str) -> None:
        """Write what was typed into the tag of the picture shown."""
        if (self._image_place is not None
                and self._win.editor.set_image_description(self._image_place,
                                                           words)):
            self._win.mark_modified()

    def _on_image_attrs_changed(self, _panel, block: str) -> None:
        """Write what the panel now says onto the picture it was opened on."""
        if self._image_place is None:
            return
        self._win.editor.set_image_attrs(self._image_place, block)
        self._win.mark_modified()

    def _sync_frontmatter_key(self, key: str, value: str) -> None:
        """
        Give *key*, which the document's frontmatter has, this *value*.

        Only the value changes; every other character stays where it was.
        """
        new_text = set_frontmatter_string(self._win.editor.get_text(), key, value)
        if new_text is None:
            return

        self._win.editor.set_text_as_user_action(new_text)
        self._win.mark_modified()
        self._win.clock.document_replaced(new_text)

    def _on_rebuild_needed(self, panel) -> None:
        """ThemePanel emitted rebuild-needed — restyle the strip, rebuild the PDF."""
        # Theme files may have been edited in place, so drop the cached CSS
        # rather than relying on the cache key alone.
        self.stop()
        self._win.converter.invalidate_render_cache()
        self._win.clock.refresh()
        self._win.builds.trigger()

    def _on_logo_size_changed(self, _panel) -> None:
        """
        The slider took a step: show the slide at once, build when it rests.

        Nothing is dropped from the preview's caches, because the size is
        part of what its stylesheet is kept under.
        """
        self._win.clock.refresh()
        self._win.builds.update_chip()
        self._rested.start()

    def _build_at_rest(self) -> None:
        self._win.builds.build_if_needed()

    def stop(self) -> None:
        """Forget the build that waits for the slider."""
        self._rested.cancel()
