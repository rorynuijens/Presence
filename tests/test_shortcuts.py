"""
test_shortcuts.py — the keyboard shortcut reference, checked against reality.

A shortcuts dialog is documentation that lives in the binary, so the failure
mode is drift: a shortcut gets bound and the reference never hears about it.
The test that matters here is therefore not "the dialog builds" but "every
accelerator the app actually binds appears in it".

Writing it found one: Ctrl+Q was bound by ``Application._setup_actions`` and
listed nowhere.
"""
import pytest

gi = pytest.importorskip("gi")
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gtk  # noqa: E402

from presence.accelerators import ACCELERATORS  # noqa: E402
from presence.resources import ui_path  # noqa: E402
from presence.shortcuts import build_shortcuts_dialog  # noqa: E402
from presence.window import MainWindow  # noqa: E402


def _normalise(accel: str) -> str | None:
    """`<primary>n` and `<Primary>n` are the same key; compare them as one."""
    ok, key, mods = Gtk.accelerator_parse(accel)
    return Gtk.accelerator_name(key, mods) if ok else None


def _items() -> list:
    """
    The dialog's rows as ui/shortcuts.blp defines them.

    Read from the builder, because the dialog makes no widgets for them until
    it is shown.
    """
    objects = Gtk.Builder.new_from_resource(ui_path("shortcuts")).get_objects()
    return [item for item in objects if isinstance(item, Adw.ShortcutsItem)]


def _documented() -> set[str | None]:
    """
    Every accelerator the shortcuts dialog lists.

    A row that names an action shows the keys of that action, which is how
    Export PDF shows both Ctrl+P and the Ctrl+Shift+E it used to answer to.
    """
    return {_normalise(accel) for item in _items()
            for accel in (ACCELERATORS[item.get_action_name()]
                          if item.get_action_name()
                          else item.get_accelerator().split())}


@pytest.fixture
def app_and_window(app_factory):
    """A registered application with one window, so accels can be read back."""
    app = app_factory()
    return app, MainWindow(application=app)


def _bound(app, win) -> dict[str, str]:
    """Every accelerator the app binds to an action, by action name."""
    out = {}
    for prefix, obj in (("win", win), ("app", app)):
        for name in obj.list_actions():
            for accel in app.get_accels_for_action(f"{prefix}.{name}"):
                out[_normalise(accel)] = f"{prefix}.{name}"
    return out


# ── The dialog itself ─────────────────────────────────────────────────────────

def test_the_reference_is_a_dialog(gtk):
    assert isinstance(build_shortcuts_dialog(), Adw.ShortcutsDialog)


def test_every_row_says_what_its_key_does(gtk):
    assert len(_items()) > 25
    assert all(item.get_title() for item in _items())


def test_every_listed_accelerator_is_a_key_gtk_can_parse(gtk):
    assert None not in _documented()


# ── Against what the app actually binds ───────────────────────────────────────

def test_every_bound_shortcut_is_documented(app_and_window):
    app, win = app_and_window
    documented = _documented()
    undocumented = {accel: action
                    for accel, action in _bound(app, win).items()
                    if accel not in documented}
    assert undocumented == {}


def test_the_reference_covers_more_than_the_actions(app_and_window):
    # Presenter navigation — Escape, the arrows, space — is read by a key
    # controller rather than bound to an action, so it can only appear here.
    app, win = app_and_window
    documented = _documented()
    for key in ("Escape", "Left", "Right", "space"):
        assert _normalise(key) in documented
