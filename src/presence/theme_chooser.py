"""
theme_chooser.py — The dialog a deck's theme is chosen in.

One dialog for everything about themes.  Choosing one is the front page;
making, installing and removing them (``theme_manager_ui``) is a page pushed
onto the same ``Adw.NavigationView``, so a writer makes a theme in the same
place they choose one.

Browsing themes is a once-per-deck task, which is why it is a dialog and
does not take up space beside the document.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

from .resources import ui_path
from .slides import colours
from .slides.themes import Theme

# Module-level cache: one CssProvider per unique colour string.
# Prevents creating 40+ redundant providers for the swatch grid.
bg_providers: dict[str, Gtk.CssProvider] = {}


def apply_bg(widget: Gtk.Widget, colour: str) -> None:
    """
    Set *colour* as the background of *widget* using a cached CSS provider.
    Providers are shared across all widgets with the same colour, so
    with 20 themes × 2 colour boxes we create at most 40 providers total
    rather than one per widget instance.
    """
    colour = colours.safe(colour, "#808080")    # it goes into a stylesheet
    if colour not in bg_providers:
        css = Gtk.CssProvider()
        rule = f"box {{ background: {colour}; }}"
        css.load_from_string(rule)
        bg_providers[colour] = css
    widget.get_style_context().add_provider(
        bg_providers[colour],
        Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
    )


@Gtk.Template(resource_path=ui_path("swatch-card"))
class SwatchCard(Gtk.ToggleButton):
    """
    One theme: its background and its accent, over its name.

    Drawn with CSS alone, so the grid is there at once.
    """

    __gtype_name__ = "PresenceSwatchCard"

    _bg_half:     Gtk.Box   = Gtk.Template.Child("bg_half")
    _accent_half: Gtk.Box   = Gtk.Template.Child("accent_half")
    _name:        Gtk.Label = Gtk.Template.Child("name")

    def __init__(self, slug: str, name: str, bg: str, accent: str) -> None:
        super().__init__()
        self.slug = slug
        apply_bg(self._bg_half, bg)
        apply_bg(self._accent_half, accent)
        self._name.set_label(name)


@Gtk.Template(resource_path=ui_path("theme-chooser"))
class ThemeChooser(Adw.Dialog):
    """
    A grid of swatches, and the way to the manage page.

    *on_chosen* is given the slug of a theme the writer picked, and
    *on_manage* is asked for the manage page each time it is opened.
    """

    __gtype_name__ = "PresenceThemeChooser"

    navigation: Adw.NavigationView = Gtk.Template.Child("navigation")
    _swatches:    Gtk.FlowBox        = Gtk.Template.Child("swatches")
    _manage_btn:  Gtk.Button         = Gtk.Template.Child("manage_btn")
    _manage_page: Adw.NavigationPage = Gtk.Template.Child("manage_page")
    _manage_view: Adw.ToolbarView    = Gtk.Template.Child("manage_view")

    def __init__(self, on_chosen: Callable[[str], None],
                 on_manage: Callable[..., None]) -> None:
        super().__init__()
        self._on_chosen = on_chosen
        self._manage_btn.connect("clicked", on_manage)

    def cards(self) -> Iterator[SwatchCard]:
        """The swatches, in the order they are shown."""
        child = self._swatches.get_first_child()
        while child is not None:
            yield child.get_child()     # a FlowBoxChild holds the card
            child = child.get_next_sibling()

    def show_themes(self, themes: dict[str, Theme], current: str) -> None:
        """Fill the grid with *themes*, with *current* picked out."""
        self._swatches.remove_all()
        first: SwatchCard | None = None
        for slug, theme in sorted(themes.items()):
            card = SwatchCard(slug, theme.name, theme.bg, theme.accent)
            if first is None:
                first = card
            else:
                card.set_group(first)
            card.set_active(slug == current)
            card.connect("toggled", self._on_toggled)
            self._swatches.append(card)

    def select(self, slug: str) -> None:
        """Pick out *slug* without that reading as the writer choosing it."""
        for card in self.cards():
            card.handler_block_by_func(self._on_toggled)
            card.set_active(card.slug == slug)
            card.handler_unblock_by_func(self._on_toggled)

    def push_manage_page(self, page: Gtk.Widget) -> None:
        """Show *page* on top of the grid, with a way back."""
        self._manage_view.set_content(page)
        self.navigation.push(self._manage_page)

    def _on_toggled(self, card: SwatchCard) -> None:
        if card.get_active():
            self._on_chosen(card.slug)
