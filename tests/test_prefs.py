"""
test_prefs.py — the presentation settings have one owner (#14).

They were four attributes on every window, written into by the Preferences
dialog and the presenter, so a change reached the window that made it and
no other.  Now the application holds one ``PresentationPrefs`` and every
window subscribes to it.
"""
import pytest

import presence.session as session_mod
from presence.prefs import PresentationPrefs


@pytest.fixture
def saves(monkeypatch):
    saved = []
    monkeypatch.setattr(session_mod, "save_presentation_prefs", saved.append)
    return saved


def test_update_saves_the_whole_set_and_tells_listeners(saves):
    prefs = PresentationPrefs()
    heard = []
    prefs.subscribe(lambda p, changed: heard.append(changed))
    prefs.update(speaking_rate=150)
    assert saves == [{"timer_minutes": 0, "auto_convert": False,
                      "presenter_notes_font": 22, "speaking_rate": 150,
                      "crossfade": False}]
    assert heard == [{"speaking_rate"}]


def test_an_unchanged_value_is_not_news(saves):
    prefs = PresentationPrefs()
    heard = []
    prefs.subscribe(lambda p, changed: heard.append(changed))
    prefs.update(speaking_rate=110)
    assert saves == [] and heard == []


def test_a_typo_is_an_error_not_a_new_setting(saves):
    with pytest.raises(AttributeError):
        PresentationPrefs().update(speaking_rat=150)


def test_unsubscribing_stops_the_news(saves):
    prefs = PresentationPrefs()
    heard = []
    stop = prefs.subscribe(lambda p, changed: heard.append(changed))
    stop()
    stop()                      # twice is harmless
    prefs.update(timer_minutes=20)
    assert heard == []


def test_load_reads_the_saved_values(monkeypatch):
    monkeypatch.setattr(session_mod, "load_presentation_prefs",
                        lambda: {"timer_minutes": 25, "auto_convert": True,
                                 "presenter_notes_font": 30, "speaking_rate": 140})
    assert PresentationPrefs.load() == PresentationPrefs(25, True, 30, 140)


# ── Every window hears it ─────────────────────────────────────────────────────

def test_two_windows_share_the_apps_prefs_and_both_are_re_timed(app_factory, saves):
    from presence.window import MainWindow
    app = app_factory()
    first, second = MainWindow(application=app), MainWindow(application=app)
    assert first.prefs is app.prefs is second.prefs

    rates = {first: [], second: []}
    for win in rates:
        win.sidebar.set_speaking_rate = rates[win].append
    app.prefs.update(speaking_rate=165)
    assert rates == {first: [165], second: [165]}


def test_a_closed_window_stops_listening(app_factory, saves):
    from presence.window import MainWindow
    app = app_factory()
    win = MainWindow(application=app)
    before = len(app.prefs._listeners)
    win._close_now()
    assert len(app.prefs._listeners) == before - 1
