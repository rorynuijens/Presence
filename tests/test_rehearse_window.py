"""
test_rehearse_window.py — what a finished rehearsal does in the window.

The times land on the strip beside the estimate, the toast offers to take
them back, and the window files them under the document (rehearsals.py).
"""
import pytest

gi = pytest.importorskip("gi")
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from presence.model import parse_deck  # noqa: E402
from presence.window import MainWindow  # noqa: E402

DECK = "# One\n\nSome words here.\n\n---\n\n# Two\n\n- a\n- b\n\n+++\n\nmore\n"


@pytest.fixture
def window(app_factory, tmp_path):
    app = app_factory()
    win = MainWindow(application=app)
    deck = tmp_path / "talk.md"
    deck.write_text(DECK)
    win.documents.file_path = deck
    win.editor.set_text(DECK)
    win.sidebar.update_from_deck(parse_deck(DECK))
    toasts = []
    win.show_toast = lambda message, **kw: toasts.append((message, kw))
    win._test_toasts = toasts
    yield win
    win._close_now()


def _stats(win) -> list[str]:
    return [row._stats_label.get_label() for row in win.sidebar._rows]


def test_a_rehearsal_shows_on_the_strip_and_can_be_undone(window):
    window.talks.keep_rehearsal(window.documents.display_path, DECK, [52.0, None])
    stats = _stats(window)
    assert "52s rehearsed" in stats[0]
    assert "rehearsed" not in stats[1]

    message, kw = window._test_toasts[-1]
    assert message == "Rehearsal timings saved for 1 slide"
    assert kw["button"] == "Undo"
    kw["on_button"]()
    assert not any("rehearsed" in s for s in _stats(window))


def test_a_new_speaking_rate_keeps_the_rest_of_the_row(window):
    """Re-timing used to drop the reveal count off every row that had one."""
    window.talks.keep_rehearsal(window.documents.display_path, DECK, [52.0, 30.0])
    window.sidebar.set_speaking_rate(200)
    stats = _stats(window)
    assert "2 steps" in stats[1]
    assert "30s rehearsed" in stats[1]


def test_the_presenter_is_handed_the_last_rehearsal(window, monkeypatch):
    window.talks.keep_rehearsal(window.documents.display_path, DECK, [52.0, 30.0])
    seen = {}

    class Recorder:
        def __init__(self, **kw):
            seen.update(kw)

        def connect(self, *a):
            pass

        def present(self):
            pass

    monkeypatch.setattr("presence.talk_controller.PresenterWindow", Recorder)
    window.builds.html_uri = "file:///x.html"
    window.builds.slide_info = [{"title": "One"}, {"title": "Two"}]
    window.builds.built_text = DECK
    window.talks.open_presenter(rehearse=True)
    assert seen["rehearse"] is True
    assert seen["rehearsed"] == [52.0, 30.0]
    seen["on_rehearsed"]([60.0, None])
    assert "1m 00s rehearsed" in _stats(window)[0]
