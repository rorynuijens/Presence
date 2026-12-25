"""
test_application.py — app lifecycle: actions, launching, file opening.

Nothing here presents a window.  What _on_activate and _on_open decide is
tested with present() replaced.

A newer autosave of a file is offered when that file is opened, by the
document controller; test_recovery.py tests that.  The app used to make the
same offer itself for the last file of the previous session, which it
reopened at launch.  It opens on the welcome page instead now, so that offer
is gone and so are its tests.
"""

import pytest

gi = pytest.importorskip("gi")
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gio  # noqa: E402

from presence.application import APP_ID, Application  # noqa: E402
from presence.window import MainWindow  # noqa: E402


# ── Actions ───────────────────────────────────────────────────────────────────

def test_the_app_registers_the_actions_gnome_expects(app_factory):
    app = app_factory()
    assert sorted(app.list_actions()) == ["about", "preferences", "quit"]


def test_quit_has_the_standard_accelerator(app_factory):
    assert app_factory().get_accels_for_action("app.quit") == ["<Control>q"]


def test_the_app_handles_files_opened_from_outside(gtk):
    app = Application()
    assert app.get_flags() & Gio.ApplicationFlags.HANDLES_OPEN
    assert app.get_application_id() == APP_ID


def test_preferences_opens_the_settings_of_the_active_window(app_factory,
                                                              monkeypatch):
    opened = []
    monkeypatch.setattr(MainWindow, "show_settings",
                        lambda self, *a: opened.append(self))
    app = app_factory()
    win = MainWindow(application=app)

    app._on_preferences()
    assert opened == [win]


def test_preferences_with_no_window_does_nothing(app_factory, monkeypatch):
    opened = []
    monkeypatch.setattr(MainWindow, "show_settings",
                        lambda self, *a: opened.append(self))
    app_factory()._on_preferences()
    assert opened == []


def test_about_names_the_app(gtk, monkeypatch):
    shown = []
    monkeypatch.setattr(Adw.AboutDialog, "present",
                        lambda self, parent=None: shown.append(self))
    Application()._on_about()
    assert len(shown) == 1
    assert shown[0].get_application_name() == "Presence"
    assert shown[0].get_application_icon() == APP_ID


# ── Opening files from outside the app ────────────────────────────────────────

@pytest.fixture
def opening(app_factory, monkeypatch):
    """An app whose windows record what they were asked to open."""
    opened = []
    monkeypatch.setattr(MainWindow, "open_file",
                        lambda self, path: opened.append((self, path)))
    monkeypatch.setattr(MainWindow, "present", lambda self: None)
    return app_factory(), opened


def _gfiles(*paths):
    return [Gio.File.new_for_path(str(p)) for p in paths]


def test_one_file_reuses_a_blank_untitled_window(opening, tmp_path):
    # Otherwise first launch shows a blank window and the file's window
    # beside it.
    app, opened = opening
    existing = MainWindow(application=app)
    doc = tmp_path / "talk.md"

    app._on_open(app, _gfiles(doc), 1, "")

    assert opened == [(existing, doc)]
    assert len(app.get_windows()) == 1


def test_a_window_with_unsaved_work_is_not_reused(opening, tmp_path):
    app, opened = opening
    existing = MainWindow(application=app)
    existing.documents.modified = True
    doc = tmp_path / "talk.md"

    app._on_open(app, _gfiles(doc), 1, "")

    assert opened[0][0] is not existing
    assert len(app.get_windows()) == 2


def test_a_window_that_already_holds_a_document_is_not_reused(opening, tmp_path):
    app, opened = opening
    existing = MainWindow(application=app)
    existing.documents.file_path = tmp_path / "other.md"
    doc = tmp_path / "talk.md"

    app._on_open(app, _gfiles(doc), 1, "")

    assert opened[0][0] is not existing
    assert len(app.get_windows()) == 2


def test_each_further_file_gets_a_window_of_its_own(opening, tmp_path):
    app, opened = opening
    MainWindow(application=app)
    one, two, three = (tmp_path / f"{n}.md" for n in ("one", "two", "three"))

    app._on_open(app, _gfiles(one, two, three), 3, "")

    assert [p for _, p in opened] == [one, two, three]
    assert len({w for w, _ in opened}) == 3




# ── Launching ─────────────────────────────────────────────────────────────────

def test_launching_with_no_file_opens_the_welcome_page(app_factory, monkeypatch):
    import presence.session as session
    session._update({"window_width": 1200})     # not the first launch
    monkeypatch.setattr(MainWindow, "present", lambda self: None)
    app = app_factory()

    app._on_activate(app)

    (win,) = app.get_windows()
    assert win.showing_welcome
    assert win.documents.file_path is None


def test_launching_does_not_reopen_the_last_deck(app_factory, monkeypatch, tmp_path):
    import presence.session as session
    last = tmp_path / "yesterday.md"
    last.write_text("# Yesterday\n")
    # What an older Presence left in the session file.
    session._update({"last_file": str(last)})
    opened = []
    monkeypatch.setattr(MainWindow, "present", lambda self: None)
    monkeypatch.setattr(MainWindow, "open_file",
                        lambda self, path: opened.append(path))
    app = app_factory()

    app._on_activate(app)

    assert opened == []


def test_a_file_opened_from_outside_reuses_the_welcome_window(opening, tmp_path):
    app, opened = opening
    win = MainWindow(application=app)
    win.show_welcome()
    doc = tmp_path / "talk.md"

    app._on_open(app, _gfiles(doc), 1, "")

    assert opened == [(win, doc)]
