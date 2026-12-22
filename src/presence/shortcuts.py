"""
shortcuts.py — Keyboard shortcut reference window.

The groups and their shortcuts are a table of translated titles, written
out as GtkBuilder XML when the window is built.  An accelerator lists its
alternatives separated by spaces, which is GTK's own syntax for it.
"""

from xml.sax.saxutils import escape

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from .i18n import _

#: (group title, [(accelerator, what it does), ...])
GROUPS: list[tuple[str, list[tuple[str, str]]]] = [
    (_("File"), [
        ('<Primary>n', _("New window")),
        ('<Primary>o', _("Open file")),
        ('<Primary>s', _("Save")),
        ('<Primary><Shift>s', _("Save as")),
        ('<Primary>p <Primary><Shift>e', _("Export PDF")),
        ('<Primary>comma', _("Settings")),
        ('<Primary>q', _("Quit")),
    ]),
    (_("Editing"), [
        ('<Primary>z', _("Undo")),
        ('<Primary><Shift>z', _("Redo")),
        ('<Primary>f', _("Find")),
        ('<Primary>h', _("Find and replace")),
        ('Escape', _("Close find bar")),
        ('<Primary>Return', _("Rebuild the PDF")),
        ('<Alt>Up', _("Move this slide up")),
        ('<Alt>Down', _("Move this slide down")),
    ]),
    (_("Markdown formatting"), [
        ('<Primary>b', _("Bold")),
        ('<Primary>i', _("Italic")),
        ('<Primary>k', _("Insert link")),
    ]),
    (_("View"), [
        ('<Primary><Shift>f', _("Focus mode (dim every slide but this one)")),
        ('F9', _("Toggle slide panel")),
        ('F10', _("Toggle theme panel")),
    ]),
    (_("Presenter mode"), [
        ('F5', _("Present (convert if needed, then present)")),
        ('<shift>F5', _("Rehearse: the presenter alone, timing every slide")),
        ('Right', _("Next slide, or the next reveal of this one")),
        ('space', _("Next slide, or the next reveal of this one")),
        ('Left', _("Back one step")),
        ('Down', _("Next slide, past anything it still reveals")),
        ('Up', _("Start of this slide, then the one before")),
        ('Page_Down', _("Next slide, or the next reveal (presentation clickers)")),
        ('g', _("All slides; pick one to go to it")),
        ('p', _("Pause or resume the timer")),
        ('b', _("Black out the audience screen")),
        ('w', _("White out the audience screen")),
        ('Escape', _("Close the slide grid, or end the presentation")),
    ]),
    (_("Help"), [
        ('<Primary>question F1', _("Keyboard shortcuts")),
    ]),
]


def _xml() -> str:
    groups = []
    for title, shortcuts in GROUPS:
        rows = "".join(
            "<child><object class=\"GtkShortcutsShortcut\">"
            f"<property name=\"accelerator\">{escape(accel)}</property>"
            f"<property name=\"title\">{escape(what)}</property>"
            "</object></child>"
            for accel, what in shortcuts)
        groups.append(
            "<child><object class=\"GtkShortcutsGroup\">"
            f"<property name=\"title\">{escape(title)}</property>"
            f"{rows}</object></child>")
    section = escape(_("Shortcuts"))
    return (
        "<?xml version=\"1.0\" encoding=\"UTF-8\"?><interface>"
        "<object class=\"GtkShortcutsWindow\" id=\"shortcuts\">"
        "<property name=\"modal\">1</property>"
        "<child><object class=\"GtkShortcutsSection\">"
        "<property name=\"section-name\">shortcuts</property>"
        f"<property name=\"title\">{section}</property>"
        f"{''.join(groups)}</object></child></object></interface>")


def build_shortcuts_window(parent) -> Gtk.ShortcutsWindow:
    builder = Gtk.Builder.new_from_string(_xml(), -1)
    win = builder.get_object("shortcuts")
    win.set_transient_for(parent)
    return win
