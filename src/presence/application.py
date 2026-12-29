"""
application.py — Adw.Application subclass.
"""

import sys
import threading
from pathlib import Path

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib

from . import build_file, pres_folder
from .accelerators import ACCELERATORS
from .document_controller import window_holding
from .i18n import _
from .window  import MainWindow
from .session import note_launch, take_guide_due
from .slides.version import app_version
from .app_id import APP_ID
from .app_logging import configure_logging
from .prefs import EditorPrefs, PresentationPrefs


def _clear_what_a_crash_left() -> None:
    """Delete the bundles and builds of windows that never got to close."""
    pres_folder.clear_abandoned()
    build_file.clear_abandoned()


class Application(Adw.Application):
    def __init__(self) -> None:
        super().__init__(
            application_id=APP_ID,
            flags=Gio.ApplicationFlags.HANDLES_OPEN,
        )
        # The app's settings, one copy for every window (prefs.py).
        self.prefs = PresentationPrefs.load()
        self.editor_prefs = EditorPrefs.load()
        self.connect("startup", self._on_startup)
        self.connect("activate", self._on_activate)
        self.connect("open", self._on_open)
        self._setup_actions()

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def _on_startup(self, _app: "Application") -> None:
        note_launch()
        # On a thread, because a bundle may be full of photographs.
        threading.Thread(target=_clear_what_a_crash_left, daemon=True).start()

    def _on_activate(self, app: "Application") -> None:
        # Started with no file: the window opens on its welcome page, which
        # offers a new deck, Open… and the recent decks.  A draft that was
        # never saved is offered back from the window itself, once it is up.
        # The very first time, the guide opens in its place.
        win = self._new_window()
        win.show_welcome()
        win.present()
        if take_guide_due():
            win.show_guide()

    def _on_open(self, app: "Application", files: list, n_files: int, hint: str) -> None:
        """
        Handle files passed on the command line or via the file manager.

        Reuses the active window if it is a fresh, unmodified, untitled window
        rather than always opening a new one, so a first launch with a file
        does not leave an empty window beside it.  A file that is open
        already is shown where it is.
        """
        existing = self.get_active_window()
        for i, gfile in enumerate(files):
            path_str = gfile.get_path()
            if not path_str:
                continue
            path = Path(path_str)
            shown = window_holding(self, path)
            if shown is not None:
                shown.present()
                continue
            if (i == 0
                    and isinstance(existing, MainWindow)
                    and not existing._modified
                    and existing._file_path is None):
                win = existing
            else:
                win = self._new_window()
            win.open_file(path)
            win.present()

    def _new_window(self) -> "MainWindow":
        return MainWindow(application=self)

    # ── Application-wide actions ──────────────────────────────────────────────

    def quit_when_saved(self) -> None:
        """
        Close every window, asking about unsaved changes as closing one does.

        ``Application.quit()`` ends the main loop with the windows still
        open, so no ``close-request`` fires and nothing asks about unsaved
        work.  The windows are closed one at a time instead, and each window
        says when it has really gone.  If the writer cancels — the question,
        or the Save as chooser behind it — that never happens and the quit
        stops there, with that window and the ones after it still open.
        """
        self._close_next_window()

    def _close_next_window(self) -> bool:
        documents = [w for w in self.get_windows() if isinstance(w, MainWindow)]
        if documents:
            documents[0].close_for_quit(
                on_closed=lambda: GLib.idle_add(self._close_next_window))
        else:
            # A talk goes on when its deck is closed.  It is ended here by
            # closing it, because quit() alone closes nothing: a rehearsal
            # keeps its times then, and the screen may blank again.
            for window in self.get_windows():
                window.close()
            self.quit()
        return GLib.SOURCE_REMOVE

    def _setup_actions(self) -> None:
        quit_action = Gio.SimpleAction.new("quit", None)
        quit_action.connect("activate", lambda *_: self.quit_when_saved())
        self.add_action(quit_action)
        self.set_accels_for_action("app.quit", ACCELERATORS["app.quit"])

        about_action = Gio.SimpleAction.new("about", None)
        about_action.connect("activate", self._on_about)
        self.add_action(about_action)

        # Standard GNOME app.preferences action
        prefs_action = Gio.SimpleAction.new("preferences", None)
        prefs_action.connect("activate", self._on_preferences)
        self.add_action(prefs_action)

    def _on_preferences(self, *_) -> None:
        win = self.get_active_window()
        if isinstance(win, MainWindow):
            win.show_settings()

    def _on_about(self, *_args) -> None:
        dialog = Adw.AboutDialog(
            application_name="Presence",
            application_icon=APP_ID,
            developer_name="Rory",
            version=app_version(),
            comments=_("Convert Markdown files to PDF slideshows."),
        )
        # GTK_LICENSE_UNKNOWN (0) — replace with e.g. Adw.AboutDialog.GTK_LICENSE_GPL_3_0
        # once the project licence is decided.
        dialog.set_license_type(0)
        dialog.present(self.get_active_window())


def main() -> int:
    configure_logging()
    app = Application()
    return app.run(sys.argv)
