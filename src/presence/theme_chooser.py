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

from .app_utils import small_texture
from .handlers import connect, connect_call
from .resources import ui_path
from .slides import colours
from .slides.render_context import DEFAULT_RATIO
from .slides.themes import ASPECT_RATIOS, Theme

# Module-level cache: one CssProvider per unique colour string.
# Prevents creating a redundant provider for every card.
bg_providers: dict[str, Gtk.CssProvider] = {}


def apply_bg(widget: Gtk.Widget, colour: str) -> None:
    """
    Set *colour* as the background of *widget* using a cached CSS provider.
    Providers are shared across all widgets with the same colour.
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
    One theme: a slide in it, over its name.

    The theme's background is there at once, and the slide once it is drawn.
    """

    __gtype_name__ = "PresenceSwatchCard"

    _frame:   Gtk.AspectFrame = Gtk.Template.Child("frame")
    _paper:   Gtk.Box         = Gtk.Template.Child("paper")
    _picture: Gtk.Picture     = Gtk.Template.Child("picture")
    _name:    Gtk.Label       = Gtk.Template.Child("name")

    #: The picture's width on a 2x display.  A window full of themes at the
    #: size they are kept at would take four times the memory.
    PICTURE_WIDTH = 352

    def __init__(self, theme: Theme) -> None:
        super().__init__()
        self.slug = theme.slug
        self._theme = theme
        self._drawn = ""            # the shape the picture was asked for at
        apply_bg(self._paper, theme.bg)
        self._name.set_label(theme.name)

    def draw(self, ratio: str) -> None:
        """Show the theme on a slide of shape *ratio*."""
        if ratio == self._drawn:
            return
        self._drawn = ratio
        width, height = ASPECT_RATIOS[ratio]
        self._frame.set_ratio(width / height)
        from .theme_manager_ui import _thumb_cache
        _thumb_cache.get_async(self._theme, ratio, self._show)

    def _show(self, png: bytes | None) -> None:
        if png:
            self._picture.set_paintable(small_texture(png, self.PICTURE_WIDTH))


@Gtk.Template(resource_path=ui_path("theme-chooser"))
class ThemeChooser(Adw.Dialog):
    """
    A grid of themes, each on a slide, and the way to the manage page.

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
        self._ratio = DEFAULT_RATIO
        self._on_manage = on_manage
        connect_call(self._manage_btn, "clicked", self._manage)
        # The pictures wait until someone looks: the dialog is made with the
        # window, and most launches never open it.
        connect(self, "map", self._on_map)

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
            card = SwatchCard(theme)
            if first is None:
                first = card
            else:
                card.set_group(first)
            card.set_active(slug == current)
            connect(card, "toggled", self._on_toggled)
            self._swatches.append(card)
        self._draw()

    def set_ratio(self, ratio: str) -> None:
        """Show the themes on slides of this shape."""
        self._ratio = ratio
        self._draw()

    def _manage(self) -> None:
        self._on_manage()

    def _on_map(self, *_args) -> None:
        self._draw()
        # The grid scrolls to what has the keyboard: the theme in use.
        self.set_focus(next((c for c in self.cards() if c.get_active()), None))

    def _draw(self) -> None:
        """Ask for the pictures, beginning around the theme in use."""
        if not self.get_mapped():
            return
        cards = list(self.cards())
        at = next((i for i, card in enumerate(cards) if card.get_active()), 0)
        for _i, card in sorted(enumerate(cards), key=lambda c: abs(c[0] - at)):
            card.draw(self._ratio)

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
