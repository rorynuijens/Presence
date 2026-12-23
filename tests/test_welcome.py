"""
test_welcome.py — What a window shows before it holds a document.

The app starts on a welcome page: Start new, Open… and the decks opened
last.  It used to reopen the last file of the previous session, which put
yesterday's deck in front of whoever started the app, without asking.
These tests build the real window and never present it.
"""

from pathlib import Path

import pytest

from presence.welcome import MAX_RECENT, folder_label


# ── The folder label, which needs no display ─────────────────────────────────

def test_a_folder_in_home_is_written_with_a_tilde():
    home = Path("/home/ann")
    assert folder_label(home / "Talks" / "deck.md", home) == "~/Talks"


def test_a_folder_outside_home_is_written_in_full():
    assert folder_label(Path("/srv/decks/deck.md"), Path("/home/ann")) == "/srv/decks"


# ── The page in the window ───────────────────────────────────────────────────

@pytest.fixture
def window(gtk, app_factory, monkeypatch):
    from presence.window import MainWindow
    monkeypatch.setattr(MainWindow, "present", lambda self: None)
    return MainWindow(application=app_factory())


@pytest.fixture
def recents(monkeypatch, tmp_path):
    import presence.window as window_mod
    paths = []
    for name in ("one", "two"):
        f = tmp_path / f"{name}.md"
        f.write_text(f"# {name}\n")
        paths.append(str(f))
    monkeypatch.setattr(window_mod, "load_recent_files", lambda: list(paths))
    return paths


def _rows(page):
    rows, i = [], 0
    while (row := page.recent_list.get_row_at_index(i)) is not None:
        rows.append(row)
        i += 1
    return rows


def test_a_window_starts_on_the_editor(window):
    # New windows (Ctrl+N, a starter, a restored draft) hold a document.
    assert not window.showing_welcome


def test_the_welcome_page_hides_the_document_controls(window, recents):
    window.show_welcome()

    assert window.showing_welcome
    for widget in window._document_controls():
        assert not widget.get_visible()
    for name in ("save", "presenter", "export", "undo", "toggle-sidebar"):
        assert not window.lookup_action(name).get_enabled(), name
    for name in ("new", "open", "shortcuts"):
        assert window.lookup_action(name).get_enabled(), name


def test_it_lists_the_recent_decks(window, recents):
    window.show_welcome()

    rows = _rows(window._welcome)
    assert [r.get_title() for r in rows] == ["one.md", "two.md"]


def test_it_lists_at_most_a_few(window, monkeypatch, tmp_path):
    import presence.window as window_mod
    many = [str(tmp_path / f"{i}.md") for i in range(MAX_RECENT + 3)]
    monkeypatch.setattr(window_mod, "load_recent_files", lambda: many)

    window.show_welcome()

    assert len(_rows(window._welcome)) == MAX_RECENT


def test_with_no_recent_decks_the_section_is_hidden(window, monkeypatch):
    import presence.window as window_mod
    monkeypatch.setattr(window_mod, "load_recent_files", lambda: [])

    window.show_welcome()

    assert _rows(window._welcome) == []
    assert not window._welcome._recent_box.get_visible()


def test_a_recent_deck_opens_in_this_window(window, recents):
    window.show_welcome()

    _rows(window._welcome)[1].emit("activated")

    assert window.documents.file_path == Path(recents[1]).resolve()
    assert window.editor.get_text() == "# two\n"
    assert not window.showing_welcome
    for widget in window._document_controls():
        assert widget.get_visible()
    assert window.lookup_action("save").get_enabled()


def test_start_new_puts_the_starter_deck_in_this_window(window, recents):
    from presence.slides.starters import DEFAULT, starter
    window.show_welcome()

    window._welcome.new_button.emit("clicked")

    assert not window.showing_welcome
    assert window.editor.get_text() == starter(DEFAULT.key).text
    assert window.documents.file_path is None
    assert len(window.get_application().get_windows()) == 1


def test_open_asks_for_a_file(window, recents, monkeypatch):
    from gi.repository import Gtk
    asked = []
    monkeypatch.setattr(Gtk.FileDialog, "open",
                        lambda self, parent, *a: asked.append(parent))
    window.show_welcome()

    window._welcome.open_button.emit("clicked")

    assert asked == [window]


def test_a_file_that_cannot_be_read_leaves_the_page_up(window, recents, tmp_path):
    window.show_welcome()
    errors = []
    window.show_error = errors.append

    window.open_file(tmp_path / "gone.md")

    assert window.showing_welcome
    assert errors
