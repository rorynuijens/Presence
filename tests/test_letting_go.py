"""
test_letting_go.py — 1.23: what is closed is forgotten.

*  A handler does not keep its owner alive (I34).
*  One delayed call, asked for as often as you like (I35).
*  A closed window goes (#65), and so do a closed dialog (#66) and the row of
   a deleted slide (#67).
"""
import gc
import os
import re
import subprocess
import sys
import weakref
from pathlib import Path

import pytest

import presence

gi = pytest.importorskip("gi")
gi.require_version("Gtk", "4.0")
from gi.repository import GLib, GObject                          # noqa: E402

from presence.handlers import (Delayed, Weakly, connect,         # noqa: E402
                               connect_call, loosely)
from presence.model import parse_deck                            # noqa: E402

SOURCE = Path(presence.__file__).parent
DECK = "".join(f"# Slide {n}\n\nwords\n\n---\n\n" for n in range(6)) + "# Last\n"


class Bell(GObject.Object):
    __gsignals__ = {"rung": (GObject.SignalFlags.RUN_LAST, None, (int,))}


class Owner:
    def __init__(self):
        self.heard = []

    def hear(self, *args):
        self.heard.append(args)
        return "heard"


def _collect():
    context = GLib.MainContext.default()
    for _ in range(3):
        while context.iteration(False):
            pass
        gc.collect()


# ── I34: handlers ─────────────────────────────────────────────────────────────

def test_a_handler_hears_what_the_signal_says_and_what_it_was_given():
    bell, owner = Bell(), Owner()
    connect(bell, "rung", owner.hear, "extra")
    connect_call(bell, "rung", owner.hear, "alone")
    bell.emit("rung", 3)
    assert owner.heard == [(bell, 3, "extra"), ("alone",)]


def test_a_handler_does_not_keep_its_owner():
    bell, owner = Bell(), Owner()
    connect(bell, "rung", owner.hear)
    gone = weakref.ref(owner)
    del owner
    gc.collect()
    assert gone() is None
    bell.emit("rung", 1)                        # and nobody answers


def test_a_handler_is_found_by_its_method():
    bell, owner = Bell(), Owner()
    connect(bell, "rung", owner.hear)
    bell.handler_block_by_func(owner.hear)
    bell.emit("rung", 1)
    assert owner.heard == []
    assert Weakly(owner.hear) != Owner().hear


def test_a_method_of_gtks_own_can_be_a_handler():
    bell, other, owner = Bell(), Bell(), Owner()
    other.connect("rung", owner.hear)
    connect_call(bell, "rung", other.emit, "rung", 7)
    bell.emit("rung", 1)
    assert owner.heard == [(other, 7)]


def test_a_widget_answers_while_python_has_forgotten_it(gtk):
    """PyGObject may drop a widget's wrapper; the widget is still there."""
    heard = []

    class Panel(gtk.Box):
        def __init__(self):
            super().__init__()
            self.name = "panel"
            self.append(gtk.Button())
            connect(self.get_first_child(), "clicked", self.hear)

        def hear(self, _button):
            heard.append(self.name)

    outside = gtk.Box()
    outside.append(Panel())
    for _ in range(3):
        gc.collect()
        outside.get_first_child().get_first_child().emit("clicked")
    assert heard == ["panel"] * 3


#: Where a handler may be connected directly: objects that live as long as the
#: app, and questions that are gone once answered.
_DIRECT = {"handlers.py", "application.py", "app_utils.py",
           "document_questions.py", "export_controller.py",
           "theme_manager_ui.py", "window.py", "buffer_text.py"}


def test_the_windows_code_connects_through_handlers():
    direct = {path.name for path in SOURCE.rglob("*.py")
              if re.search(r"\.connect(_after)?\(|set_\w*func\(self\.|"
                           r"connect(_call)?\([^)]*lambda", path.read_text())}
    assert direct <= _DIRECT


# ── I35: one timer ────────────────────────────────────────────────────────────

def test_a_delayed_call_is_made_once_however_often_it_is_asked_for():
    made = []
    later = Delayed(5, lambda: made.append(later.waiting))
    for _ in range(4):
        later.start()
    assert later.waiting
    while later.waiting:
        GLib.MainContext.default().iteration(True)
    assert made == [False]


def test_a_cancelled_call_is_not_made():
    made = []
    later = Delayed(1, lambda: made.append(1))
    later.start()
    later.cancel()
    later.cancel()                              # safe to say twice
    after = Delayed(20, lambda: None)
    after.start()
    while after.waiting:
        GLib.MainContext.default().iteration(True)
    assert made == []


# ── #65: a closed window ──────────────────────────────────────────────────────

def test_a_closed_window_goes_with_everything_in_it(app_factory):
    from presence.window import MainWindow
    win = MainWindow(application=app_factory())
    win.editor.set_text(DECK)
    win.sidebar.update_from_deck(parse_deck(DECK))
    parts = {"window": win, "editor": win.editor, "text": win.editor._buffer,
             "view": win.editor._view, "strip": win.sidebar,
             "row": win.sidebar._rows[0], "inspector": win._inspector,
             "panel": win._inspector.theme_panel, "builds": win.builds,
             "converter": win.converter}
    gone = {name: loosely(part) for name, part in parts.items()}
    parts.clear()
    win._close_now()
    del win
    _collect()
    assert [name for name, ref in gone.items() if ref() is not None] == []


def test_a_window_that_showed_the_manage_page_goes_too(app_factory):
    from presence.window import MainWindow
    win = MainWindow(application=app_factory())
    panel = win._inspector.theme_panel
    panel.refresh_themes()
    panel._on_manage_themes()
    gone = loosely(win)
    win._close_now()
    del win, panel
    _collect()
    assert gone() is None


#: Frees a closed window from code that has no builtins, as the making of a
#: namedtuple is.  PyGObject cannot pass an object to a handler then, and
#: crashes, so this has a process of its own.
_FREED_AT_A_BAD_MOMENT = """
import gc, sys
from presence.application import Application
from gi.repository import Gio, GLib
from presence.handlers import loosely
from presence.model import parse_deck
from presence.window import MainWindow

app = Application()
app.set_application_id("io.test.freed")
app.set_flags(Gio.ApplicationFlags.NON_UNIQUE)
app.register(None)
gc.disable()
win = MainWindow(application=app)
win.sidebar.update_from_deck(parse_deck(sys.argv[1]))
gone, held = loosely(win), [win]
held.append(held)                       # only the collector can free it
win._close_now()
del win
while GLib.MainContext.default().iteration(False):
    pass
assert gone() is not None, "freed too early to tell"
del held
eval("lambda collect: collect()", {"__builtins__": {}})(gc.collect)
assert gone() is None, "not freed"
print("freed")
"""


def test_a_window_can_be_freed_in_the_middle_of_anything(gtk, tmp_path):
    env = os.environ | {"PYTHONPATH": str(SOURCE.parent),
                        "GSETTINGS_BACKEND": "memory"}
    for kind in ("CONFIG", "CACHE", "DATA"):
        env[f"XDG_{kind}_HOME"] = str(tmp_path / kind)
    done = subprocess.run(
        [sys.executable, "-X", "faulthandler", "-c", _FREED_AT_A_BAD_MOMENT,
         DECK], env=env, capture_output=True, text=True, timeout=60)
    assert (done.returncode, done.stdout.strip()) == (0, "freed"), done.stderr


# ── #66: a closed dialog ──────────────────────────────────────────────────────

def test_a_closed_theme_editor_goes(gtk):
    from presence.slides.themes import BUILTIN_THEMES
    from presence.theme_editor import ThemeEditor
    parent = gtk.Window()
    editor = ThemeEditor(parent, BUILTIN_THEMES["light"])
    gone = loosely(editor)
    editor._on_destroy()
    del editor
    _collect()
    assert gone() is None
    parent.destroy()


def test_a_closed_settings_dialog_goes(app_factory):
    from presence.settings_dialog import SettingsDialog
    from presence.window import MainWindow
    win = MainWindow(application=app_factory())
    dialog = SettingsDialog(win.prefs, win.editor_prefs)
    gone = loosely(dialog)
    del dialog
    _collect()
    assert gone() is None
    win.destroy()


# ── #67: the row of a deleted slide ───────────────────────────────────────────

def test_the_row_of_a_deleted_slide_goes(gtk):
    from presence.sidebar import Sidebar
    strip = Sidebar()
    strip.update_from_deck(parse_deck(DECK))
    rows = [loosely(row) for row in strip._rows]
    strip.update_from_deck(parse_deck("# One\n"))
    _collect()
    assert [row() is None for row in rows] == [False] + [True] * 6
