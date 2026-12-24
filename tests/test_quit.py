"""
test_quit.py — Ctrl+Q asks about unsaved work, one window at a time.

``Application.quit()`` ends the main loop with every window still open, so
no ``close-request`` fires: bound straight to the quit action, it dropped
the unsaved words of every window without a question.  The quit now closes
the windows in turn and stops at the first the writer chooses to keep.

The question itself is replaced with a recorder, so nothing presents.
"""
import pytest

gi = pytest.importorskip("gi")
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import GLib  # noqa: E402

from presence.window import MainWindow  # noqa: E402


def _drain():
    ctx = GLib.MainContext.default()
    while ctx.pending():
        ctx.iteration(False)


@pytest.fixture
def quitting(app_factory, monkeypatch):
    """An app, a way to add windows, and the questions they were asked."""
    app = app_factory()
    asked = []
    quits = []
    monkeypatch.setattr(app, "quit", lambda: quits.append(True))

    def window(text="# A deck\n", modified=False):
        win = MainWindow(application=app)
        win.editor.set_text(text)
        win.clock.document_replaced(text)
        if modified:
            win.mark_modified()

        def ask(on_save, on_discard):
            asked.append((win, on_save, on_discard))
        monkeypatch.setattr(win.documents, "show_unsaved_dialog", ask)
        return win

    return app, window, asked, quits


def _open(app):
    return [w for w in app.get_windows() if isinstance(w, MainWindow)]


def test_quit_is_not_the_bare_quit(quitting):
    app, window, asked, quits = quitting
    window(modified=True)
    app.activate_action("quit", None)
    _drain()
    assert len(asked) == 1, "an unsaved window must be asked about"
    assert quits == []
    assert len(_open(app)) == 1


def test_clean_windows_close_without_a_question(quitting):
    app, window, asked, quits = quitting
    window(), window()
    app.quit_when_saved()
    _drain()
    assert asked == []
    assert _open(app) == []
    assert quits == [True]


def test_cancelling_stops_the_quit_and_keeps_the_rest(quitting):
    app, window, asked, quits = quitting
    window(modified=True), window(modified=True)
    app.quit_when_saved()
    _drain()
    assert len(asked) == 1
    # Cancel is the dialog doing nothing: neither continuation runs.
    _drain()
    assert len(_open(app)) == 2
    assert quits == []
    assert len(asked) == 1, "the next window must not be asked after a cancel"


def test_discarding_moves_on_to_the_next_window(quitting):
    app, window, asked, quits = quitting
    window(modified=True), window(modified=True)
    app.quit_when_saved()
    _drain()
    first, _save, discard = asked[0]
    discard()
    _drain()
    assert first not in _open(app)
    assert len(asked) == 2
    asked[1][2]()
    _drain()
    assert _open(app) == []
    assert quits == [True]


def test_a_save_that_never_lands_never_resumes_the_quit(quitting):
    """A cancelled Save as chooser never calls on_save; nothing waits on it."""
    app, window, asked, quits = quitting
    kept = window(modified=True)
    app.quit_when_saved()
    _drain()
    assert len(asked) == 1
    # Neither continuation is called — the chooser was dismissed.  Saving
    # by hand later is a save of its own, with no quit attached.
    _drain()
    assert _open(app) == [kept]
    assert quits == []


def test_closing_a_bundle_window_removes_its_unpacked_copy(quitting, tmp_path):
    """
    The cleanup lived only in the window's "destroy" handler, which does not
    run while the app does, so every .pres opened left its unpacked folder
    in the temp directory.
    """
    app, window, _asked, _quits = quitting
    win = window()
    unpacked = tmp_path / "presence-bundle"
    unpacked.mkdir()
    (unpacked / "slides.md").write_text("# A deck\n")
    win.documents.pres_temp_dir = unpacked
    win._close_now()
    assert not unpacked.exists()
