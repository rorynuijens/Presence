"""
test_starters.py — File › New window, and the decks it starts from.

Two things are pinned here.

**The starters are real decks.**  Each one is written only in syntax Presence
already understands, and builds without a single warning — a starter that
overflows a slide teaches the writer the wrong thing on their first minute.
Between them they show every structural marker, because learning them from a
deck is the point.

**Opening a new window asks nothing about this one.**  Ctrl+N used to ask
whether to save the current document first.  Answering Discard left that
document's edits on screen but marked it saved, so closing it later did not
ask, and the edits were gone.  Nothing in this window is being replaced, so
there is nothing to ask.
"""

import logging

import pytest

from presence.slides.starters import STARTERS, DEFAULT, starter


# ── The decks ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("st", [s for s in STARTERS if s.text], ids=lambda s: s.key)
def test_every_starter_builds_without_a_warning(st, tmp_path, caplog):
    from presence.slides.convert import convert

    src = tmp_path / f"{st.key}.md"
    src.write_text(st.text)
    with caplog.at_level(logging.WARNING):
        convert(src, tmp_path / f"{st.key}.pdf", None, None, None, False)

    assert (tmp_path / f"{st.key}.pdf").stat().st_size > 0
    # Presence's own warnings: overflow, missing pictures, unknown theme.
    # WeasyPrint's notes about the stylesheet are not about the deck.
    ours = [r.getMessage() for r in caplog.records
            if r.levelno >= logging.WARNING and r.name.startswith("presence")]
    assert ours == []


def test_between_them_the_starters_show_every_marker():
    together = "\n".join(s.text for s in STARTERS)
    for marker in ("\n---\n", "\n|||\n", "\n^^^\n", "\n+++\n", "<!-- reveal: lists -->"):
        assert marker in together, marker


def test_blank_is_blank():
    assert starter("blank").text == ""


def test_an_unknown_key_falls_back_to_the_default():
    assert starter("nonsense") is DEFAULT


def test_keys_are_unique():
    assert len({s.key for s in STARTERS}) == len(STARTERS)


# ── The window ────────────────────────────────────────────────────────────────

gi = pytest.importorskip("gi")


@pytest.fixture
def window(app_factory, monkeypatch):
    from presence.window import MainWindow

    # new_window() presents the window it makes.  A test run must never
    # throw a window onto the desktop, so build it without presenting.
    made = []

    def _new_window(self):
        win = MainWindow(application=self.get_application())
        made.append(win)
        return win
    monkeypatch.setattr(MainWindow, "new_window", _new_window)

    app = app_factory()
    win = MainWindow(application=app)
    yield win, made
    for w in made + [win]:
        w.destroy()


def _submenu_items(menu, label):
    from gi.repository import Gio
    for i in range(menu.get_n_items()):
        sec = menu.get_item_link(i, Gio.MENU_LINK_SECTION)
        for m in ([sec] if sec else []) + [menu]:
            for j in range(m.get_n_items()):
                if m.get_item_attribute_value(j, "label").get_string() == label:
                    sub = m.get_item_link(j, Gio.MENU_LINK_SUBMENU)
                    if sub is not None:
                        return [
                            (sub.get_item_attribute_value(k, "label").get_string(),
                             sub.get_item_attribute_value(k, "action").get_string(),
                             sub.get_item_attribute_value(k, "target").get_string())
                            for k in range(sub.get_n_items())
                        ]
    return None


def test_the_menu_offers_every_starter(window):
    win, _made = window
    items = _submenu_items(win._menu_btn.get_menu_model(), "New window")

    assert items == [(s.label, "win.new-from", s.key) for s in STARTERS]


def test_choosing_a_starter_opens_it_in_a_new_window(window):
    from gi.repository import GLib
    win, made = window

    win.activate_action("win.new-from", GLib.Variant.new_string("lecture"))

    assert len(made) == 1
    assert made[0].editor.get_text() == starter("lecture").text
    assert made[0].documents.modified is False


def test_ctrl_n_opens_the_default_starter(window):
    win, made = window

    win.activate_action("win.new", None)

    assert made[0].editor.get_text() == DEFAULT.text


def test_a_new_window_asks_nothing_and_leaves_this_one_unsaved(window, monkeypatch):
    from gi.repository import Adw
    win, made = window
    asked = []
    monkeypatch.setattr(Adw.AlertDialog, "present", lambda d, *a: asked.append(d))
    win.editor.set_text("# Words I have not saved\n")
    win.documents.modified = True

    win.activate_action("win.new", None)

    assert asked == []
    assert len(made) == 1
    assert win.documents.modified is True          # closing must still ask


def test_discard_then_cancelling_the_chooser_still_counts_as_unsaved(window, monkeypatch):
    """Open… → Discard → cancel the file chooser leaves the words unsaved."""
    from gi.repository import Adw
    win, _made = window
    dialogs = []
    monkeypatch.setattr(Adw.AlertDialog, "present", lambda d, *a: dialogs.append(d))
    win.documents.modified = True

    # The continuation is what a cancelled chooser amounts to: nothing.
    win.documents.check_unsaved(lambda: None)
    dialogs[0].emit("response", "discard")

    assert win.documents.modified is True
