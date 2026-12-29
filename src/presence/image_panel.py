"""
image_panel.py — What one picture was told, in the right-hand inspector.

Placement is automatic by default, and this panel is where a writer overrules
it for the picture they are looking at.  Everything it sets is written into
an attribute block on that image's own tag — see ``slides/image_attrs.py``,
which owns the vocabulary and is the only code that formats it.

**Every row's first choice is "Automatic".**  That is not a null option, it
is the product's actual default: a picture with nothing pinned is arranged
from the slide's content, and returning a row to Automatic has to be able to
give that back.  So the panel writes only what differs, and a picture with
every row on Automatic carries no block at all rather than a block spelling
out the defaults.

**Being told is not choosing.**  ``select_attrs()`` fills the rows in from
the picture the writer just clicked, and must not read as that writer
setting seven values — it would write the block back, mark the document
modified and start a build, on nothing but a click.  Every setter here is
wrapped in ``handler_block_by_func``, and the rows are ``Adw.ComboRow``
rather than toggle groups because a toggle group's initial ``set_active``
fires while the panel is being built.

Signals
-------
attrs-changed        (block: str) — the formatted block, "" for automatic
description-changed  (text: str)  — what the picture shows, as typed
"""

from __future__ import annotations

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw, GObject, Gdk

from .handlers import connect
from .i18n import _
from .resources import ui_path
from .slides.image_attrs import IMAGE_ALIGNMENTS, format_attrs

# Each row is (token written to the document, label shown to the writer).
# "" is Automatic — the absence of a token, not a token meaning "auto".
_PLACEMENTS = [
    ("",           _("Automatic")),
    ("left",       _("Left of the text")),
    ("right",      _("Right of the text")),
    ("top",        _("Above the text")),
    ("bottom",     _("Below the text")),
    ("background", _("Fill slide, behind text")),
    ("full",       _("Fill slide, text hidden")),
]

_FITS = [
    ("",        _("Automatic")),
    ("cover",   _("Cover")),
    ("contain", _("Contain")),
]

# Spelled out, not made from the token, so each can be translated.
_ALIGNMENT_LABELS = {
    "center": _("Center"), "left": _("Left"), "right": _("Right"),
    "top": _("Top"), "bottom": _("Bottom"),
}
_ALIGNMENTS = [("", _("Automatic"))] + [
    (a, _ALIGNMENT_LABELS.get(a, a.capitalize())) for a in IMAGE_ALIGNMENTS
]

_FILTERS = [
    ("",          _("None")),
    ("bw",        _("Black & white")),
    ("greyscale", _("Greyscale")),
    ("sepia",     _("Sepia")),
    ("blur",      _("Blur")),
    ("lighten",   _("Lighten")),
    ("darken",    _("Darken")),
]


# What the tint button shows when there is no tint.  A colour button always
# paints something, and what it painted unset was an arbitrary red — which
# reads as a tint that is switched on.
_NO_TINT_SWATCH = Gdk.RGBA()
_NO_TINT_SWATCH.parse("#b5b5b5")


@Gtk.Template(resource_path=ui_path("image-panel"))
class ImagePanel(Gtk.Box):
    """
    The controls for the picture under the writer's cursor.

    Holds no reference to the document: it is told what the picture says with
    ``select_attrs()`` and emits what it should now say.  The window owns the
    write, because the editor owns the buffer.
    """

    __gtype_name__ = "PresenceImagePanel"

    __gsignals__ = {
        "attrs-changed": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "description-changed": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
    }

    _desc:        Adw.EntryRow  = Gtk.Template.Child("description")
    _pos_row:     Adw.ComboRow  = Gtk.Template.Child("pos_row")
    _fit_row:     Adw.ComboRow  = Gtk.Template.Child("fit_row")
    _align_row:   Adw.ComboRow  = Gtk.Template.Child("align_row")
    _filter_row:  Adw.ComboRow  = Gtk.Template.Child("filter_row")
    _opacity:     Gtk.Scale     = Gtk.Template.Child("opacity_scale")
    _opacity_val: Gtk.Label     = Gtk.Template.Child("opacity_val")
    _tint_row:    Adw.ActionRow = Gtk.Template.Child("tint_row")
    _tint_btn:    Gtk.ColorDialogButton = Gtk.Template.Child("tint_btn")
    _tint_clear:  Gtk.Button    = Gtk.Template.Child("tint_clear")
    _reset:       Gtk.Button    = Gtk.Template.Child("reset")

    def __init__(self) -> None:
        super().__init__()

        # What the picture currently says. Rebuilt from the rows on every
        # change, so the block written back is always the whole answer rather
        # than a patch onto whatever was there.
        self._attrs: dict = {}
        self._loading = False

        self._tint_btn.set_rgba(_NO_TINT_SWATCH)
        for row, options in ((self._pos_row, _PLACEMENTS),
                             (self._fit_row, _FITS),
                             (self._align_row, _ALIGNMENTS),
                             (self._filter_row, _FILTERS)):
            row.set_model(Gtk.StringList.new([label for _token, label in options]))
            connect(row, "notify::selected", self._on_changed)
        connect(self._desc, "changed", self._on_described)
        connect(self._opacity, "value-changed", self._on_changed)
        connect(self._tint_btn, "notify::rgba", self._on_tint_picked)
        connect(self._tint_clear, "clicked", self._on_tint_cleared)
        connect(self._reset, "clicked", self._on_reset)

    # ── Being told ───────────────────────────────────────────────────────

    def select_attrs(self, attrs: dict, description: str = "") -> None:
        """
        Show what *attrs* pins, without emitting.

        Called every time the writer moves onto a picture, including onto the
        one already showing, so it must be idempotent and must never read as
        a choice — see the class docstring.
        """
        self._attrs = dict(attrs or {})
        self._loading = True
        try:
            # Not while it says so already: that would move the cursor.
            if self._desc.get_text() != description:
                self._desc.set_text(description)

            self._select(self._pos_row, _PLACEMENTS,
                         self._attrs.get("position", ""))
            self._select(self._fit_row, _FITS, self._attrs.get("fit", ""))

            focal = self._attrs.get("focal") or ""
            align = focal[6:] if focal.startswith("focal-") else ""
            self._select(self._align_row, _ALIGNMENTS, align)

            filt = self._attrs.get("filter") or ""
            self._select(self._filter_row, _FILTERS, filt)

            opacity = self._attrs.get("opacity", 100)
            self._opacity.handler_block_by_func(self._on_changed)
            self._opacity.set_value(opacity)
            self._opacity.handler_unblock_by_func(self._on_changed)
            self._opacity_val.set_label(f"{int(opacity)}%")

            self._show_tint(self._attrs.get("tint"))
        finally:
            self._loading = False

    def _select(self, row: Adw.ComboRow, options: list, token: str) -> None:
        """Set *row* to *token* without the change reading as a choice."""
        index = next((i for i, (tok, _label) in enumerate(options) if tok == token), 0)
        row.handler_block_by_func(self._on_changed)
        row.set_selected(index)
        row.handler_unblock_by_func(self._on_changed)

    def _show_tint(self, tint: str | None) -> None:
        """Show *tint*, or the neutral swatch where there is none."""
        rgba = Gdk.RGBA()
        tinted = bool(tint) and rgba.parse(tint)
        self._tint_btn.handler_block_by_func(self._on_tint_picked)
        self._tint_btn.set_rgba(rgba if tinted else _NO_TINT_SWATCH)
        self._tint_btn.handler_unblock_by_func(self._on_tint_picked)
        self._tint_row.set_subtitle(tint if tinted else _("None"))
        self._tint_clear.set_visible(tinted)

    # ── Choosing ─────────────────────────────────────────────────────────

    def _token(self, row: Adw.ComboRow, options: list) -> str:
        return options[row.get_selected()][0] if row.get_selected() >= 0 else ""

    def _on_described(self, _row) -> None:
        if not self._loading:
            self.emit("description-changed", self._desc.get_text())

    def _on_changed(self, *_args) -> None:
        """Any row moved: rebuild the whole block and say so."""
        if self._loading:
            return

        attrs: dict = {}

        if pos := self._token(self._pos_row, _PLACEMENTS):
            attrs["position"] = pos
        if fit := self._token(self._fit_row, _FITS):
            attrs["fit"] = fit
        if align := self._token(self._align_row, _ALIGNMENTS):
            attrs["focal"] = f"focal-{align}"
        if filt := self._token(self._filter_row, _FILTERS):
            attrs["filter"] = filt
            if filt == "blur":
                # Keep whatever strength the document already carried; the
                # token's default fills in for a picture that had none.
                blur = self._attrs.get("blur")
                if blur:
                    attrs["blur"] = blur

        opacity = int(round(self._opacity.get_value()))
        self._opacity_val.set_label(f"{opacity}%")
        if opacity < 100:
            attrs["opacity"] = opacity

        if self._tint_clear.get_visible():
            rgba = self._tint_btn.get_rgba()
            tint = "#" + "".join(f"{round(channel * 255):02x}" for channel
                                 in (rgba.red, rgba.green, rgba.blue))
            attrs["tint"] = tint
            self._tint_row.set_subtitle(tint)

        self._attrs = attrs
        self.emit("attrs-changed", format_attrs(attrs))

    def _on_tint_picked(self, *_args) -> None:
        """
        A colour was picked, which is also how a tint gets turned *on*.

        The clear button is the panel's record of whether there is a tint at
        all — Gdk.RGBA has no "unset" — so it is shown here rather than only
        when a tinted picture is loaded.
        """
        if self._loading:
            return
        self._tint_clear.set_visible(True)
        self._on_changed()

    def _on_tint_cleared(self, _btn) -> None:
        self._show_tint(None)
        self._on_changed()

    def _on_reset(self, _btn) -> None:
        """Give the picture back to the layout."""
        self.select_attrs({}, self._desc.get_text())
        self.emit("attrs-changed", "")
