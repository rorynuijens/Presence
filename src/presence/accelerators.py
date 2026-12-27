"""
accelerators.py — Which keys run which action.

Accelerators are lists: a standard key GNOME reserves for a verb goes first,
and any older binding this app taught follows it.  This is the only place
they are written: the shortcuts dialog names the actions, and a tooltip gets
its key from :func:`with_key`.
"""

from __future__ import annotations

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

ACCELERATORS: dict[str, list[str]] = {
    "win.new":              ["<primary>n"],
    "win.open":             ["<primary>o"],
    "win.save":             ["<primary>s"],
    "win.save-as":          ["<primary><shift>s"],
    # A manual rebuild, for power users.
    "win.convert":          ["<primary>Return"],
    "win.undo":             ["<primary>z"],
    "win.redo":             ["<primary><shift>z"],
    "win.find":             ["<primary>f"],
    "win.find-replace":     ["<primary>h"],
    # Ctrl+P is the system's Print, and a deck printed to a file is exactly
    # what Export PDF writes.
    "win.export":           ["<primary>p", "<primary><shift>e"],
    # F5 is what every other presentation tool starts a slideshow with, and
    # Shift+F5 is the same view, alone, timing every slide.
    "win.presenter":        ["F5"],
    "win.rehearse":         ["<shift>F5"],
    # F1 is Help, and the guide is the help Presence has.
    "win.guide":            ["F1"],
    "win.shortcuts":        ["<primary>question"],
    "win.bold":             ["<primary>b"],
    "win.italic":           ["<primary>i"],
    "win.link":             ["<primary>k"],
    "win.toggle-sidebar":   ["F9"],
    "win.toggle-theme-panel": ["F10"],
    "win.focus-mode":       ["<primary><shift>f"],
    # The Application's actions, but only a window is ever around to bind them.
    "app.preferences":      ["<primary>comma"],
    "app.quit":             ["<primary>q"],
}


def with_key(text: str, action: str) -> str:
    """
    *text* with the first key of *action* behind it: "Present (F5)".

    A text that says more about its key has a ``{key}`` where it goes.
    """
    _ok, key, mods = Gtk.accelerator_parse(ACCELERATORS[action][0])
    label = Gtk.accelerator_get_label(key, mods)
    return (text.format(key=label) if "{key}" in text
            else f"{text} ({label})")

#: Actions that act on a document, and so have nothing to act on while the
#: welcome page is up.  New, Open, the recent files and the shortcuts stay.
DOCUMENT_ACTIONS = (
    "save", "save-as", "convert", "undo", "redo", "find", "find-replace",
    "export", "export-html", "export-images", "export-handout",
    "export-script", "open-pdf", "show-output", "copy-pdf-path",
    "presenter", "rehearse", "insert-image", "insert-comment",
    "bold", "italic", "link", "toggle-sidebar", "toggle-theme-panel",
    "focus-mode",
)
