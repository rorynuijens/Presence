"""
rows.py — The widgets the theme editor's form is made of.

Presets and fonts are plain buttons: an action that fills the fields in,
never a mode the dialog is in.  A toggle button's initial ``set_active``
would fire while the form is being built and overwrite the theme being
edited before the writer touched anything.
"""

from __future__ import annotations

import re
from collections.abc import Callable

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GObject, Gtk, Pango

from ..handlers import Weakly, connect
from ..i18n import _
from ..resources import ui_path
from ..slides import colours


# ── Colours ───────────────────────────────────────────────────────────────────

def hex_to_rgba(colour: str) -> Gdk.RGBA:
    """The picker's colour for *colour*; grey when it is not one."""
    parsed = colours.parse(colour) or colours.parse("#808080")
    rgba = Gdk.RGBA()
    rgba.red, rgba.green, rgba.blue = (c / 255 for c in parsed[:3])
    rgba.alpha = parsed[3]
    return rgba


def rgba_to_hex(rgba: Gdk.RGBA) -> str:
    """The picker's colour as ``#rrggbb``."""
    return colours.from_floats(rgba.red, rgba.green, rgba.blue)


def _apply_swatch_colour(widget: Gtk.Widget, colour: str) -> None:
    provider = Gtk.CssProvider()
    # The value is typed by the writer or read from a theme.json, and goes
    # into a stylesheet: only an accepted colour is written.
    rule = f"box {{ background-color: {colours.safe(colour, '#808080')}; }}"
    provider.load_from_string(rule)
    widget.get_style_context().add_provider(
        provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
    )


_EMPTY_SWATCH = "colour-row-empty-swatch"
_EMPTY_SWATCH_CSS = f"""
    .{_EMPTY_SWATCH} {{
        background-image: linear-gradient(
            to bottom right,
            transparent calc(50% - 1px),
            @borders calc(50% - 1px),
            @borders calc(50% + 1px),
            transparent calc(50% + 1px)
        );
        background-color: @card_bg_color;
    }}
"""
_empty_swatch_ready = False


def _ensure_empty_swatch_css() -> None:
    """Install the diagonal line an empty field's swatch shows, once."""
    global _empty_swatch_ready
    if _empty_swatch_ready:
        return
    provider = Gtk.CssProvider()
    provider.load_from_string(_EMPTY_SWATCH_CSS)
    Gtk.StyleContext.add_provider_for_display(
        Gdk.Display.get_default(), provider,
        Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
    )
    _empty_swatch_ready = True


@Gtk.Template(resource_path=ui_path("colour-row"))
class ColourRow(Adw.ActionRow):
    """
    A colour picker and its hex value, kept in step in both directions.

    The title, the subtitle and *nullable* are set where the row is declared;
    :meth:`start` gives it its colour.  An empty nullable row shows a
    diagonal line rather than a white square.
    """

    __gtype_name__ = "PresenceColourRow"

    nullable = GObject.Property(type=bool, default=False)

    _picker: Gtk.ColorDialogButton = Gtk.Template.Child("picker")
    _entry:  Gtk.Entry             = Gtk.Template.Child("entry")

    def start(self, initial: str, callback: Callable[[str], None]) -> None:
        """Show *initial*, and tell *callback* every colour chosen after it."""
        title = self.get_title()
        self._callback = callback
        self._updating = False
        _ensure_empty_swatch_css()

        # CSS a person types, the same in every language.
        example = "inherit" if self.nullable else "#rrggbb"
        self._entry.set_placeholder_text(example)  # untranslated
        self._entry.update_property(
            [Gtk.AccessibleProperty.LABEL], [_("{title} colour, hex value").format(title=title)]
        )
        self._picker.set_tooltip_text(_("Choose {name} colour").format(name=title.lower()))
        self._picker.update_property(
            [Gtk.AccessibleProperty.LABEL], [_("{title} colour").format(title=title)]
        )
        if initial:
            self._entry.set_text(initial)
        self._picker.set_rgba(hex_to_rgba(initial) if initial else Gdk.RGBA())
        if self.nullable and not initial:
            self._set_empty_swatch()

        connect(self._entry, "changed", self._on_entry_changed)
        connect(self._picker, "notify::rgba", self._on_picker_changed)

    def set_colour(self, hex_val: str) -> None:
        """Programmatically update both picker and entry without re-entrancy."""
        self._updating = True
        try:
            self._entry.set_text(hex_val)
            self._picker.set_rgba(hex_to_rgba(hex_val))
            self._clear_empty_swatch()
        finally:
            self._updating = False

    def _set_empty_swatch(self) -> None:
        self._picker.add_css_class(_EMPTY_SWATCH)

    def _clear_empty_swatch(self) -> None:
        self._picker.remove_css_class(_EMPTY_SWATCH)

    def _on_entry_changed(self, entry: Gtk.Entry) -> None:
        if self._updating:
            return
        text = entry.get_text().strip()
        if not text and self.nullable:
            self._set_empty_swatch()
            self._callback("")
            return
        if re.match(r'^#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?$', text):
            self._updating = True
            try:
                self._picker.set_rgba(hex_to_rgba(text))
                self._clear_empty_swatch()
            finally:
                self._updating = False
            self._callback(text)

    def _on_picker_changed(self, picker, *_) -> None:
        if self._updating:
            return
        hex_val = rgba_to_hex(picker.get_rgba())
        self._updating = True
        try:
            self._entry.set_text(hex_val)
            self._clear_empty_swatch()
        finally:
            self._updating = False
        self._callback(hex_val)


@Gtk.Template(resource_path=ui_path("callout-row"))
class CalloutRow(Adw.ExpanderRow):
    """One callout's three colours and its badge character, together."""

    __gtype_name__ = "PresenceCalloutRow"

    _bg_row:     ColourRow    = Gtk.Template.Child("bg_row")
    _fg_row:     ColourRow    = Gtk.Template.Child("fg_row")
    _border_row: ColourRow    = Gtk.Template.Child("border_row")
    _icon_row:   Adw.EntryRow = Gtk.Template.Child("icon_row")

    def start(self, triple: tuple, icon: str,
              on_colours: Callable[[tuple], None],
              on_icon: Callable[[str], None]) -> None:
        """Show *triple* and *icon*, and report every change after that."""
        self._on_colours = on_colours
        self._triple     = list(triple)
        rows = (self._bg_row, self._fg_row, self._border_row)
        for i, (row, initial) in enumerate(zip(rows, triple)):
            row.start(initial, Weakly(self._on_changed, i))
        self._icon_row.set_text(icon)
        self._on_icon = on_icon
        connect(self._icon_row, "changed", self._on_icon_changed)

    def _on_changed(self, idx: int, value: str) -> None:
        self._triple[idx] = value
        self._on_colours(tuple(self._triple))

    def _on_icon_changed(self, row: Adw.EntryRow) -> None:
        self._on_icon(row.get_text())


# ── Presets ───────────────────────────────────────────────────────────────────

@Gtk.Template(resource_path=ui_path("palette-button"))
class PaletteButton(Gtk.Button):
    """A palette preset: its background and accent over its name."""

    __gtype_name__ = "PresencePaletteButton"

    _bg_half:     Gtk.Box   = Gtk.Template.Child("bg_half")
    _accent_half: Gtk.Box   = Gtk.Template.Child("accent_half")
    _name:        Gtk.Label = Gtk.Template.Child("name")

    def __init__(self, label: str, bg: str, accent: str) -> None:
        super().__init__()
        tip = _("Apply the {label} palette").format(label=label)
        self.set_tooltip_text(tip)
        self.update_property([Gtk.AccessibleProperty.LABEL], [tip])
        _apply_swatch_colour(self._bg_half, bg)
        _apply_swatch_colour(self._accent_half, accent)
        self._name.set_label(label)


@Gtk.Template(resource_path=ui_path("font-button"))
class FontButton(Gtk.Button):
    """A font on offer: its name over a few words set in it."""

    __gtype_name__ = "PresenceFontButton"

    _name:   Gtk.Label = Gtk.Template.Child("name")
    _sample: Gtk.Label = Gtk.Template.Child("sample")

    def __init__(self, label: str, stack: str, sample: str) -> None:
        super().__init__()
        self.set_tooltip_text(_("Use {label} for the body font").format(label=label))
        self.update_property(
            [Gtk.AccessibleProperty.LABEL],
            [_("Use {label} for the body font — {sample}").format(label=label, sample=sample)],
        )
        self._name.set_label(label)
        self._sample.set_label(sample)
        family = stack.split(",")[0].strip().strip("'\"")
        attributes = Pango.AttrList()
        attributes.insert(Pango.AttrFontDesc.new(
            Pango.FontDescription.from_string(f"{family} 14")))
        self._sample.set_attributes(attributes)
