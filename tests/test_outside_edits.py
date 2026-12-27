"""
test_outside_edits.py — Noticing when another program changes the open file.

Decks are plain Markdown, so they are also edited in git and in other
editors.  Presence used to notice nothing: it kept showing the old text and
the next Save wrote it over the other program's work without a word.

What must hold:

*  A change made elsewhere to a document with no unsaved edits is simply
   loaded, as one undoable step.
*  A change made elsewhere to a document *with* unsaved edits is never
   loaded over them; the banner says what happened and offers Reload.
*  Save asks before writing over a change made elsewhere.
*  This window's own writes — saving, and re-packing a bundle after a
   build — never count as a change made elsewhere.
"""

import os
import time

import pytest

from presence.document_controller import DocumentController
from tests.test_document_controller import FakeWindow, FakeEditor


@pytest.fixture(autouse=True)
def tmp_session(monkeypatch, tmp_path):
    import presence.session as s
    monkeypatch.setattr(s, "_config_dir", lambda: tmp_path / "config")
    monkeypatch.setattr(s, "_data_dir",   lambda: tmp_path / "data")


class Editor(FakeEditor):
    """The stand-in editor, plus the undoable replace a reload uses."""

    def __init__(self, text=""):
        super().__init__(text)
        self.cursor = 0
        self.user_actions = 0

    def set_text_as_user_action(self, text):
        self._text = text
        self.user_actions += 1

    def get_cursor_offset(self):          return self.cursor
    def place_cursor_at_offset(self, o):  self.cursor = min(o, len(self._text))


class Banner:
    def __init__(self):
        self.title, self.button, self.revealed, self.handler = None, None, False, None

    def connect(self, _signal, handler): self.handler = handler
    def set_title(self, t):              self.title = t
    def set_button_label(self, b):       self.button = b
    def set_revealed(self, r):           self.revealed = r
    def click(self):                     self.handler(self)


def opened(tmp_path, text="# One\n"):
    """A controller holding talk.md, as if it had just been opened."""
    path = tmp_path / "talk.md"
    path.write_text(text)
    win = FakeWindow()
    win.editor = Editor()
    doc = DocumentController(win)
    banner = Banner()
    doc.outside.attach_banner(banner)
    doc.load_into_editor(path)
    return doc, win, banner, path


def change_elsewhere(path, text):
    """Write *path* as another program would, with a visibly newer mtime."""
    path.write_text(text)
    later = time.time() + 5
    os.utime(path, (later, later))


# ── Noticing ──────────────────────────────────────────────────────────────────

def test_nothing_happens_while_the_file_is_untouched(tmp_path):
    doc, win, banner, _path = opened(tmp_path)

    doc.outside.check()

    assert not doc.disk.changed()
    assert banner.revealed is False
    assert win.editor.user_actions == 0


def test_a_clean_document_takes_the_new_version_as_one_undoable_step(tmp_path):
    doc, win, banner, path = opened(tmp_path)
    win.editor.cursor = 3

    change_elsewhere(path, "# One, from git\n")
    doc.outside.check()

    assert win.editor.get_text() == "# One, from git\n"
    assert win.editor.user_actions == 1            # Ctrl+Z brings it back
    assert win.editor.cursor == 3                  # the cursor stays put
    assert doc.modified is False
    assert banner.revealed is False
    assert win.toasts                              # and the writer is told
    assert not doc.disk.changed()


def test_unsaved_edits_are_never_replaced_without_asking(tmp_path):
    doc, win, banner, path = opened(tmp_path)
    win.editor._text = "# My unsaved words\n"
    doc.modified = True

    change_elsewhere(path, "# Theirs\n")
    doc.outside.check()

    assert win.editor.get_text() == "# My unsaved words\n"
    assert banner.revealed is True
    assert "changed by another program" in banner.title
    assert banner.button == "Reload"


def test_reload_from_the_banner_takes_their_version(tmp_path):
    doc, win, banner, path = opened(tmp_path)
    win.editor._text = "# Mine\n"
    doc.modified = True
    change_elsewhere(path, "# Theirs\n")
    doc.outside.check()

    banner.click()

    assert win.editor.get_text() == "# Theirs\n"
    assert doc.modified is False
    assert banner.revealed is False


def test_a_deleted_file_offers_to_save_it_back(tmp_path):
    doc, win, banner, path = opened(tmp_path)
    path.unlink()

    doc.outside.check()

    assert banner.revealed is True
    assert banner.button == "Save"
    banner.click()
    assert path.read_text() == "# One\n"
    assert banner.revealed is False


# ── Saving over it ────────────────────────────────────────────────────────────

def test_save_asks_before_writing_over_a_change_made_elsewhere(tmp_path, monkeypatch):
    doc, win, _banner, path = opened(tmp_path)
    asked = []
    monkeypatch.setattr(doc, "_ask_overwrite", lambda on_done: asked.append(on_done))
    win.editor._text = "# Mine\n"
    doc.modified = True
    change_elsewhere(path, "# Theirs\n")

    doc.save()

    assert len(asked) == 1
    assert path.read_text() == "# Theirs\n"       # nothing written yet


def test_save_anyway_writes_and_runs_the_continuation(tmp_path):
    doc, win, _banner, path = opened(tmp_path)
    win.editor._text = "# Mine\n"
    change_elsewhere(path, "# Theirs\n")
    done = []

    doc.write_document(on_done=lambda: done.append(True), overwrite=True)

    assert path.read_text() == "# Mine\n"
    assert done == [True]
    assert not doc.disk.changed()


def test_this_windows_own_save_is_not_a_change_made_elsewhere(tmp_path):
    doc, win, banner, path = opened(tmp_path)
    win.editor._text = "# Saved here\n"

    doc.save()
    doc.outside.check()

    assert path.read_text() == "# Saved here\n"
    assert banner.revealed is False
    assert win.editor.user_actions == 0


def test_saving_a_file_deleted_elsewhere_does_not_ask(tmp_path, monkeypatch):
    doc, win, _banner, path = opened(tmp_path)
    monkeypatch.setattr(doc, "_ask_overwrite",
                        lambda on_done: pytest.fail("asked about a missing file"))
    path.unlink()

    doc.save()

    assert path.exists()


# ── The watch itself ──────────────────────────────────────────────────────────

def test_the_file_watch_notices_without_being_asked(tmp_path):
    """The monitor fires and the settle timer runs check_disk on its own."""
    from gi.repository import GLib

    doc, win, _banner, path = opened(tmp_path)
    assert doc.disk._monitor is not None

    change_elsewhere(path, "# From outside\n")
    ctx = GLib.MainContext.default()
    deadline = time.monotonic() + 5
    while win.editor.get_text() != "# From outside\n" and time.monotonic() < deadline:
        ctx.iteration(False)
        time.sleep(0.01)

    assert win.editor.get_text() == "# From outside\n"
    doc.shut_down()
    assert doc.disk._monitor is None
