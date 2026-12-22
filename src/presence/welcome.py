"""
welcome.py — What a window shows before it holds a document.

The app opens here when it is started with no file. A status page names
the app and offers the two ways to begin, "Start new" and "Open…", with the
decks opened most recently beneath them. Choosing any of them puts a
document in the window, and the window then shows the editor instead.

The page only says what was chosen. The window does the opening, so this
module knows nothing about documents, files on disk or the editor.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

from .i18n import _
from .app_id import APP_ID

#: How many recent decks the page lists. The menu's Recent files lists
#: eight; the page has the buttons above it and stays shorter.
MAX_RECENT = 5


def folder_label(path: Path, home: Path | None = None) -> str:
    """The folder *path* is in, with the home folder written as ``~``."""
    folder = path.parent
    home = Path.home() if home is None else home
    try:
        return str(Path("~") / folder.relative_to(home))
    except ValueError:
        return str(folder)


class WelcomePage(Adw.Bin):
    """The page a window shows before a document is open in it."""

    def __init__(self, on_new: Callable[[], None],
                 on_open: Callable[[], None],
                 on_open_recent: Callable[[Path], None]) -> None:
        super().__init__()
        self._on_open_recent = on_open_recent

        self.status = Adw.StatusPage(
            icon_name=APP_ID,
            title=_("Presence"),
            description=_("Write a talk in Markdown and present it."),
        )
        self.status.add_css_class("compact")
        self.set_child(self.status)

        self.new_button = Gtk.Button(label=_("Start new"))
        self.new_button.add_css_class("pill")
        self.new_button.add_css_class("suggested-action")
        self.new_button.connect("clicked", lambda *_: on_new())

        self.open_button = Gtk.Button(label=_("Open…"))
        self.open_button.add_css_class("pill")
        self.open_button.connect("clicked", lambda *_: on_open())

        buttons = Gtk.Box(spacing=12, halign=Gtk.Align.CENTER)
        buttons.append(self.new_button)
        buttons.append(self.open_button)

        self._recent_title = Gtk.Label(label=_("Recent"), xalign=0)
        self._recent_title.add_css_class("heading")
        self.recent_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.recent_list.add_css_class("boxed-list")
        self.recent_list.update_property(
            [Gtk.AccessibleProperty.LABEL], [_("Recent decks")])

        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        column.append(buttons)
        recent = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6,
                         margin_top=24)
        recent.append(self._recent_title)
        recent.append(self.recent_list)
        column.append(recent)
        self._recent_box = recent

        clamp = Adw.Clamp(maximum_size=420, child=column)
        self.status.set_child(clamp)

    def show_recent(self, paths: list[str]) -> None:
        """List *paths*, newest first. With none, the section is hidden."""
        while (row := self.recent_list.get_row_at_index(0)) is not None:
            self.recent_list.remove(row)
        shown = [Path(p) for p in paths[:MAX_RECENT]]
        for path in shown:
            row = Adw.ActionRow(activatable=True)
            # Markup off before the text goes in: a file name may hold an
            # ampersand or a "<".
            row.set_use_markup(False)
            row.set_title(path.name)
            row.set_subtitle(folder_label(path))
            row.set_tooltip_text(str(path))
            row.add_suffix(Gtk.Image.new_from_icon_name("go-next-symbolic"))
            row.connect("activated", lambda _row, p=path: self._on_open_recent(p))
            self.recent_list.append(row)
        self._recent_box.set_visible(bool(shown))
