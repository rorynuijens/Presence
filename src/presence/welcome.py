"""
welcome.py — What a window shows before it holds a document.

The app opens here when it is started with no file. A status page names
the app and offers the two ways to begin, "Start new" and "Open…", with the
guide and the decks opened most recently beneath them. Choosing any of them puts a
document in the window, and the window then shows the editor instead.

The page only says what was chosen. The window does the opening, so this
module knows nothing about documents, files on disk or the editor.
"""

from __future__ import annotations

from pathlib import Path
from collections.abc import Callable

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

from .app_id import APP_ID
from .handlers import Weakly, connect_call
from .resources import ui_path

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


@Gtk.Template(resource_path=ui_path("welcome-page"))
class WelcomePage(Adw.Bin):
    """The page a window shows before a document is open in it."""

    __gtype_name__ = "PresenceWelcomePage"

    status:      Adw.StatusPage = Gtk.Template.Child("status")
    new_button:  Gtk.Button     = Gtk.Template.Child("new_button")
    open_button: Gtk.Button     = Gtk.Template.Child("open_button")
    guide_button: Gtk.Button    = Gtk.Template.Child("guide_button")
    recent_list: Gtk.ListBox    = Gtk.Template.Child("recent_list")
    _recent_box: Gtk.Box        = Gtk.Template.Child("recent_box")

    def __init__(self) -> None:
        super().__init__()
        self.status.set_icon_name(APP_ID)

    def start(self, on_new: Callable[[], None],
              on_open: Callable[[], None],
              on_guide: Callable[[], None],
              on_open_recent: Callable[[Path], None]) -> None:
        """Say who is told of each of the four choices."""
        self._on_open_recent = Weakly(on_open_recent)
        connect_call(self.new_button, "clicked", on_new)
        connect_call(self.open_button, "clicked", on_open)
        connect_call(self.guide_button, "clicked", on_guide)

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
            connect_call(row, "activated", self._open_recent, path)
            self.recent_list.append(row)
        self._recent_box.set_visible(bool(shown))

    def _open_recent(self, path: Path) -> None:
        self._on_open_recent(path)
