"""
accelerators.py — Which keys run which action.

Accelerators are lists: a standard key GNOME reserves for a verb goes first,
and any older binding this app taught follows it.  ``shortcuts.py`` shows
these to the writer, and test_shortcuts.py holds the two together.
"""

from __future__ import annotations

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
    # Ctrl+? is the HIG's key for this; F1 is Help, and is bound here only
    # because Presence ships no help manual for it to open.
    "win.shortcuts":        ["<primary>question", "F1"],
    "win.bold":             ["<primary>b"],
    "win.italic":           ["<primary>i"],
    "win.link":             ["<primary>k"],
    "win.toggle-sidebar":   ["F9"],
    "win.toggle-theme-panel": ["F10"],
    "win.focus-mode":       ["<primary><shift>f"],
    # The Application's action, but only a window is ever around to bind it.
    "app.preferences":      ["<primary>comma"],
}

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
