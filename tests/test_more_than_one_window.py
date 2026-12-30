"""
test_more_than_one_window.py — 1.26: windows that know about each other.

The app's settings are one object, so no window saves over another's (#74,
I45); a choice in the inspector leaves the writer where they were (#75); a
file is the same file whichever way its folder is reached (#76); and a deck
that is open already is shown instead of opened twice (I43).
"""

from pathlib import Path

import pytest

gi = pytest.importorskip("gi")
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from presence.model import parse_deck  # noqa: E402
from tests.decks import save_as  # noqa: E402

DECK = ("---\ntheme: light\nratio: '16:9'\n---\n\n# One\n\n---\n\n# Two\n\n"
        "---\n\n# Three\n\n---\n\n# Four\n\nThe cursor is here.\n\n---\n\n# Five\n")


@pytest.fixture
def window(app_factory):
    """Makes windows of one app, and closes them again."""
    from presence.window import MainWindow
    app, made = app_factory(), []

    def make(text: str = "") -> MainWindow:
        win = MainWindow(application=app)
        win.editor.set_text(text)
        win.clock.document_replaced(text, slide=0)
        made.append(win)
        return win
    yield make
    for win in made:
        win.documents.modified = False
        win._close_now()


# ── #75: a choice in the inspector keeps your place ───────────────────────────

@pytest.mark.parametrize("key, value", [("theme", "dark"), ("ratio", "4:3")])
def test_a_choice_leaves_the_cursor_in_its_slide(window, key, value):
    win = window(DECK)
    win.editor.place_cursor_at_offset(DECK.index("cursor is"))
    assert win.panels.on_choice(key, value)
    text = win.editor.get_text()
    assert parse_deck(text).meta[key] == value
    assert text[win.editor.get_cursor_offset():].startswith("cursor is here")
    win.editor.undo()
    assert win.editor.get_text() == DECK, "one undo step"


# ── #76: the same file, reached another way ───────────────────────────────────

@pytest.mark.parametrize("name", ["talk.md", "talk.pres"])
def test_a_file_saved_through_a_link_is_known_to_be_open(window, tmp_path, name,
                                                         monkeypatch):
    (tmp_path / "real").mkdir()
    (tmp_path / "link").symlink_to(tmp_path / "real")
    first, second = window("# A\n"), window("")
    save_as(first.documents, tmp_path / "link" / name)
    first.documents.packer.finish()
    assert (tmp_path / "real" / name).exists()

    asked = []
    monkeypatch.setattr("presence.document_controller.ask_already_open",
                        lambda *args, **kwargs: asked.append(kwargs))
    second.open_file(tmp_path / "real" / name)
    assert len(asked) == 1
    assert second.documents.file_path is None


# ── I43: the window that has it ───────────────────────────────────────────────

@pytest.fixture
def talk(tmp_path):
    path = tmp_path / "talk.md"
    path.write_text(DECK)
    return path


def test_the_question_leads_to_the_window_that_has_the_file(window, talk,
                                                            monkeypatch):
    first, second = window(), window()
    first.open_file(talk)
    asked, shown = [], []
    monkeypatch.setattr("presence.document_controller.ask_already_open",
                        lambda *args, **kwargs: asked.append(kwargs))
    second.open_file(talk)
    first.present = lambda: shown.append(first)
    asked[0]["on_show"]()
    assert shown == [first] and second.documents.file_path is None
    # It can be closed while the question is up; then the file opens here.
    first._close_now()
    asked[0]["on_show"]()
    assert shown == [first] and second.documents.file_path == talk


def test_a_file_from_the_file_manager_is_shown_where_it_is(window, talk,
                                                           monkeypatch):
    from gi.repository import Gio
    from presence.application import Application
    win = window()
    win.open_file(talk)
    app, shown = win.get_application(), []
    win.present = lambda: shown.append(win)
    before = len(app.get_windows())
    Application._on_open(app, app, [Gio.File.new_for_path(str(talk))], 1, "")
    assert shown == [win]
    assert len(app.get_windows()) == before, "no empty window beside it"


def test_opening_a_file_again_in_its_own_window_asks_nothing(window, talk,
                                                             monkeypatch):
    win = window()
    win.open_file(talk)
    monkeypatch.setattr("presence.document_controller.ask_already_open",
                        lambda *_args, **_kwargs: pytest.fail("asked"))
    win.open_file(talk)


# ── #74, I45: one home for the editor's settings ──────────────────────────────

def test_one_window_does_not_undo_anothers_settings(window):
    """Dark chosen in one window, then the font size changed in the other."""
    from presence.session import load_editor_prefs
    from presence.settings_dialog import SettingsDialog
    first, second = window("# A\n"), window("# B\n")
    first._inspector.theme_panel._on_theme_chosen("dark")
    dialog = SettingsDialog(second.prefs, second.editor_prefs)
    dialog._font_spin_row.set_value(18)
    saved = load_editor_prefs()
    assert (saved["theme"], saved["font_size"]) == ("dark", 18)


def test_a_change_reaches_every_window(window, tmp_path):
    first, second = window("# A\n"), window("# B\n")
    logo = tmp_path / "mark.png"
    first.editor_prefs.update(theme="dark", ratio="4:3", logo=str(logo),
                              logo_scale=1.5, font_size=18, line_length=80,
                              line_numbers=False)
    for win in (first, second):
        conv, panel = win.converter, win._inspector.theme_panel
        assert (conv.theme, conv.ratio, conv.logo_path, conv.logo_scale) == (
            "dark", "4:3", logo, 1.5)
        assert panel._asked == "dark" and panel._shown_ratio() == "4:3"
        assert panel._logo_row.get_subtitle() == "mark.png"
        assert panel._logo_scale.get_value() == pytest.approx(1.5)
        assert (win.editor._font_size, win.editor._line_length) == (18, 80)
        assert not win.editor._view.get_show_line_numbers()


def test_a_deck_with_its_own_theme_keeps_it(window):
    other, own = window("# A\n"), window(DECK)
    other._inspector.theme_panel._on_theme_chosen("dark")
    assert own._inspector.theme_panel._asked == "light"
    assert own.editor.get_text() == DECK


def test_another_windows_choice_is_shown_but_not_built(window, monkeypatch):
    first, second = window("# A\n"), window("# B\n")
    built = []
    for win in (first, second):
        monkeypatch.setattr(win.builds, "trigger", lambda win=win: built.append(win))
    first._inspector.theme_panel._on_theme_chosen("dark")
    assert built == [first]
    assert second.clock._resizing.waiting, "its slide is drawn again"


def test_focus_mode_is_each_windows_own(window):
    first, second = window("# A\n"), window("# B\n")
    first._set_focus_mode(True)
    assert not second.editor.get_focus_mode()
    assert window("# C\n").editor.get_focus_mode(), "the next one opens in it"


def test_the_defaults_are_the_same_wherever_they_are_read():
    from presence.prefs import EditorPrefs, PresentationPrefs
    assert EditorPrefs.load() == EditorPrefs()
    assert PresentationPrefs.load() == PresentationPrefs()


def test_only_the_settings_themselves_are_saved():
    """Nobody else writes them, so nobody can write old ones."""
    from presence import prefs
    source = Path(prefs.__file__).parent
    writers = {p.name for p in source.rglob("*.py")
               if "save_editor_prefs(" in p.read_text(encoding="utf-8")}
    assert writers == {"prefs.py", "session.py"}


# ── What changes when the text is replaced ────────────────────────────────────

@pytest.mark.parametrize("old, new", [
    ("one two three", "one 2 three"), ("aaa", "aaaa"), ("aaaa", "aaa"),
    ("", "x"), ("x", ""), ("é€😀 b", "é€😀😀 b"), ("same", "same"),
])
def test_replacing_the_text_gives_exactly_that_text(window, old, new):
    win = window(old)
    win.editor.set_text_as_user_action(new)
    assert win.editor.get_text() == new
