"""
test_settings_dialog.py — Preferences: the app's settings, not the document's.

The invariant this file exists for is **one setting, one home**.  Theme,
aspect ratio and logo belong to the deck and live in the inspector, which
writes them into the frontmatter.  They used to appear here as well, and on a
deck that pinned `theme:` only one of the two worked: the frontmatter wins in
`converter._render_context()`, so moving the control here ran a build and
brought the slides back unchanged.  A test that walks the dialog and finds no
such row is the cheapest guard against that coming back.
"""
import pytest

gi = pytest.importorskip("gi")
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gio  # noqa: E402

import presence.session as session_mod  # noqa: E402
from presence.prefs import EditorPrefs, PresentationPrefs  # noqa: E402
from presence.resources import ui_path  # noqa: E402
from presence.settings_dialog import SettingsDialog  # noqa: E402


@pytest.fixture
def settings(gtk, monkeypatch):
    """A real SettingsDialog over real settings, writing nothing to disk."""
    editor_saves = []
    pres_saves   = []
    monkeypatch.setattr(session_mod, "save_editor_prefs", editor_saves.append)
    monkeypatch.setattr(session_mod, "save_presentation_prefs", pres_saves.append)

    def build(presentation=None, editor=None):
        prefs = PresentationPrefs(**presentation or {})
        editor_prefs = EditorPrefs(**editor or {})
        dialog = SettingsDialog(prefs, editor_prefs)
        dialog._test_prefs        = prefs
        dialog._test_editor_prefs = editor_prefs
        dialog._test_editor_saves = editor_saves
        dialog._test_pres_saves   = pres_saves
        # An Adw.PreferencesDialog exposes no page list and builds no widget
        # tree until it is presented, which a test must not do.  The pages
        # themselves walk fine.
        dialog._test_pages        = [dialog._presentation_page,
                                     dialog._editor_page]
        return dialog
    return build


def _walk_titles(widget) -> list[str]:
    found = []
    if isinstance(widget, Adw.PreferencesRow):
        found.append(widget.get_title())
    child = widget.get_first_child()
    while child is not None:
        found.extend(_walk_titles(child))
        child = child.get_next_sibling()
    return found


def _row_titles(dialog) -> list[str]:
    """Every preferences row title on every page of the dialog."""
    out = []
    for page in dialog._test_pages:
        out.extend(_walk_titles(page))
    return out


def _page_titles(dialog) -> list[str]:
    return [p.get_title() for p in dialog._test_pages]


# ── One setting, one home ─────────────────────────────────────────────────────

def test_preferences_holds_no_control_that_belongs_to_the_document(settings):
    # Theme, ratio and logo are the deck's, and the inspector writes them into
    # its frontmatter.  A copy here can only set this machine's default, which
    # the frontmatter then overrides — the control would silently do nothing.
    titles = " | ".join(_row_titles(settings())).lower()
    for owned_by_the_document in ("screen ratio", "aspect", "logo"):
        assert owned_by_the_document not in titles


def test_preferences_holds_the_settings_that_are_the_apps(settings):
    titles = _row_titles(settings())
    for app_setting in ("Talk length", "Speaking rate", "Rebuild on every save",
                        "Font size", "Line length guide"):
        assert app_setting in titles


def test_preferences_has_the_two_pages_it_documents(settings):
    assert _page_titles(settings()) == ["Presentation", "Editor"]


def test_the_template_holds_no_other_page():
    # _test_pages names the two pages, so a third would go unnoticed there.
    ui = Gio.resources_lookup_data(
        ui_path("settings-dialog"), Gio.ResourceLookupFlags.NONE).get_data()
    assert ui.decode().count('class="AdwPreferencesPage"') == 2


def test_preferences_is_no_longer_a_theme_library(settings):
    # Installing, editing and removing themes was a third page here.  A
    # library of content is not a setting, and keeping it under Settings
    # split the subject: the inspector chose a theme, this dialog made one.
    # It is a page of the inspector's theme chooser now.
    titles = _row_titles(settings())
    for moved in ("Install from file", "Create new theme",
                  "Open themes folder"):
        assert moved not in titles


# ── Opening with what was saved ───────────────────────────────────────────────

def test_the_dialog_opens_showing_the_saved_values(settings):
    dialog = settings(
        presentation={"timer_minutes": 25, "speaking_rate": 140,
                      "auto_convert": True},
        editor={"line_length": 80, "line_numbers": False},
    )
    assert int(dialog._timer_spin_row.get_value()) == 25
    assert int(dialog._rate_spin_row.get_value()) == 140
    assert int(dialog._ll_spin_row.get_value()) == 80
    assert dialog._switch_rows["line_numbers"].get_active() is False
    assert dialog._switch_rows["syntax_highlight"].get_active() is True


def test_opening_the_dialog_saves_nothing(settings):
    # Showing a saved value must not count as the writer changing it.
    dialog = settings(
        presentation={"timer_minutes": 25, "speaking_rate": 140,
                      "auto_convert": True, "crossfade": True},
        editor={"line_length": 80, "line_numbers": False},
    )
    assert dialog._test_editor_saves == []
    assert dialog._test_pres_saves == []


# ── Timing ────────────────────────────────────────────────────────────────────

def test_a_target_duration_reaches_the_prefs_and_is_saved(settings):
    dialog = settings()
    dialog._timer_spin_row.set_value(20)

    assert dialog._test_prefs.timer_minutes == 20
    saved = dialog._test_pres_saves[-1]
    assert saved["timer_minutes"] == 20
    # Written whole, so a change to one key cannot drop the others.
    assert set(saved) == {"timer_minutes", "auto_convert",
                          "presenter_notes_font", "speaking_rate",
                          "crossfade"}


def test_a_speaking_rate_tells_everyone_who_listens(settings):
    # The strip quotes a per-slide time from the same rate, in every
    # window.  The dialog used to tell only the window it opened over; now
    # it tells the prefs, and each window subscribes.
    dialog = settings()
    heard = []
    dialog._test_prefs.subscribe(lambda prefs, changed: heard.append(
        (prefs.speaking_rate, changed)))
    dialog._rate_spin_row.set_value(150)

    assert heard == [(150, {"speaking_rate"})]
    assert dialog._test_pres_saves[-1]["speaking_rate"] == 150


def test_convert_on_save_is_remembered(settings):
    dialog = settings()
    row = Adw.SwitchRow()
    row.set_active(True)
    dialog._on_auto_convert_toggled(row, None)

    assert dialog._test_prefs.auto_convert is True
    assert dialog._test_pres_saves[-1]["auto_convert"] is True


def test_the_timing_prefs_carry_the_presenter_font_they_did_not_change(settings):
    dialog = settings(presentation={"presenter_notes_font": 30})
    dialog._timer_spin_row.set_value(5)
    assert dialog._test_pres_saves[-1]["presenter_notes_font"] == 30


# ── The editor ────────────────────────────────────────────────────────────────

def test_the_font_size_and_the_guide_are_saved(settings):
    dialog = settings()
    dialog._font_spin_row.set_value(18)
    dialog._ll_spin_row.set_value(72)
    assert dialog._test_editor_prefs == EditorPrefs(font_size=18, line_length=72)
    assert dialog._test_editor_saves[-1] == dialog._test_editor_prefs.as_dict()


def test_every_editor_switch_changes_its_own_setting(settings):
    dialog = settings()
    heard = []
    dialog._test_editor_prefs.subscribe(lambda _prefs, changed: heard.append(changed))
    for name, row in dialog._switch_rows.items():
        row.set_active(not row.get_active())
        assert heard.pop() == {name}
        assert getattr(dialog._test_editor_prefs, name) is row.get_active()


def test_building_on_save_is_not_an_editor_setting(settings):
    """It is about the PDF, so it is on the page about presenting (I44)."""
    dialog = settings()
    assert "Rebuild on every save" in _walk_titles(dialog._presentation_page)
    assert "Rebuild on every save" not in _walk_titles(dialog._editor_page)
