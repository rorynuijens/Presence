"""
test_kept_files.py — What Presence keeps between launches, and lets go (1.32).

*  A damaged settings file is put aside, not written over (#92).
*  An autosave that cannot be read is said to be, and one that is partly
   damaged is read as well as it can be (#93).
*  Old logos, and the times of decks that are gone, do not stay for ever (#94).
"""

import json
import os
import time

import pytest

from presence import session
from presence.rehearsals import DeckRehearsals
from presence.slides.rehearsal import Rehearsal, SlideTime

DAY = 86400


def _age(path, days: float) -> None:
    then = time.time() - days * DAY
    os.utime(path, (then, then))


# ── #92: a damaged settings file ──────────────────────────────────────────────

@pytest.mark.parametrize("damaged", [
    b'{"editor_theme": "berlin", "recent_fi', b"\xff\xfe\x00", b"[1, 2]", b"",
    b"[" * 200_000,
])
@pytest.mark.parametrize("change", [
    lambda path: session.save_editor_prefs({"ratio": "4:3"}),
    lambda path: session.save_recent_file(path),
    lambda path: session.save_allowed_sites(path, ["example.org"]),
])
def test_damaged_settings_are_put_aside_whole(tmp_path, damaged, change):
    session._session_file().write_bytes(damaged)
    assert session.load_editor_prefs()["theme"] == "light"      # still starts
    change(tmp_path / "talk.md")
    assert session._damaged_file().read_bytes() == damaged
    assert len(json.loads(session._session_file().read_text())) == 1


def test_a_later_change_leaves_what_was_put_aside():
    session._session_file().write_text("{oops")
    session.save_editor_prefs({"ratio": "4:3"})
    session.save_editor_prefs({"theme": "dark"})
    assert session._damaged_file().read_text() == "{oops"
    assert session.load_editor_prefs()["ratio"] == "4:3"


@pytest.mark.skipif(os.geteuid() == 0, reason="root may read anything")
def test_settings_that_cannot_be_read_are_not_written_over():
    session.save_editor_prefs({"theme": "berlin"})
    session._session_file().chmod(0)
    session.save_editor_prefs({"ratio": "4:3"})
    session._session_file().chmod(0o600)
    assert session.load_editor_prefs()["theme"] == "berlin"
    assert not session._damaged_file().exists()


# ── #93: an autosave that cannot be read ──────────────────────────────────────

@pytest.fixture
def recovery(tmp_path):
    pytest.importorskip("gi")
    from presence.document_controller import DocumentController
    from tests.test_document_controller import FakeWindow
    win = FakeWindow("")
    doc = DocumentController(win)
    session.recovery_dir().mkdir(parents=True)
    draft = session.untitled_recovery_path("old")
    return doc.recovery, win, draft


def test_a_draft_that_is_not_text_says_so(recovery):
    drafts, win, draft = recovery
    draft.write_bytes(b"\x00\x81\xff")
    drafts.restore(draft)
    assert "not a text file" in win.errors[0]
    assert draft.exists() and win.editor.get_text() == ""


def test_a_draft_with_a_damaged_letter_comes_back_with_a_warning(recovery):
    drafts, win, draft = recovery
    draft.write_bytes(b"# Mostly fine \xe9\n")
    drafts.restore(draft)
    assert win.editor.get_text().startswith("# Mostly fine")
    assert win.errors == [] and "Unicode" in win.toasts[0]


def test_the_autosave_of_a_file_that_is_not_text_says_so(recovery, tmp_path, monkeypatch):
    drafts, win, _draft = recovery
    deck = tmp_path / "talk.md"
    deck.write_text("# A\n")
    _age(deck, 1)
    session.recovery_path_for(deck).write_bytes(b"\x00\x81")
    drafts._documents.file_path = deck
    monkeypatch.setattr("presence.draft_recovery.ask_restore_autosave",
                        lambda _w, _n, restore, on_discard: restore())
    drafts.check_after_open(deck)
    assert "not a text file" in win.errors[0]


# ── #94: logos ────────────────────────────────────────────────────────────────

def _logo(tmp_path, content: bytes, name="logo.png"):
    src = tmp_path / name
    src.write_bytes(content)
    return session.persist_logo(src)


def test_only_a_logo_long_out_of_use_goes(tmp_path):
    used, old, recent = (_logo(tmp_path, c) for c in (b"used", b"old", b"recent"))
    session.save_editor_prefs({"logo": str(used)})
    _age(used, 900)
    _age(old, 31)
    _age(recent, 5)
    assert session.prune_logos() == [old]
    assert used.exists() and recent.exists() and not old.parent.exists()


def test_a_logo_just_replaced_has_its_month(tmp_path):
    used = _logo(tmp_path, b"used")
    session.save_editor_prefs({"logo": str(used)})
    _age(used, 900)
    session.prune_logos()                       # a launch while it is in use
    session.save_editor_prefs({"logo": ""})
    assert session.prune_logos() == [] and used.exists()


# ── #94: rehearsal times ──────────────────────────────────────────────────────

def _rehearsed(deck):
    deck.parent.mkdir(exist_ok=True)
    deck.write_text("# A\n")
    DeckRehearsals().record(deck, "# A\n", [12.0])
    return session.rehearsal_path_for(deck)


def test_the_times_of_a_deck_that_is_gone_go_after_a_month(tmp_path):
    decks = [tmp_path / name for name in ("gone.md", "just.md", "there.md")]
    gone, just, there = map(_rehearsed, decks)
    for deck in decks[:2]:
        deck.unlink()
    _age(gone, 31)
    _age(just, 29)
    _age(there, 900)
    assert session.prune_rehearsals() == [gone]
    assert just.exists() and there.exists()


def test_a_deck_on_a_disk_that_is_not_there_is_not_gone(tmp_path):
    deck = tmp_path / "usb" / "talk.md"
    times = _rehearsed(deck)
    deck.unlink()
    deck.parent.rmdir()
    _age(times, 300)
    assert session.prune_rehearsals() == []
    _age(times, 500)
    assert session.prune_rehearsals() == [times]


def test_times_from_before_learn_whose_they_are(tmp_path):
    deck = tmp_path / "talk.md"
    deck.write_text("# A\n")
    kept = session.rehearsal_path_for(deck)
    Rehearsal([SlideTime("k", "A", 9.0)]).write(kept)
    _age(kept, 300)
    assert session.prune_rehearsals() == [], "nobody can say whose they are"

    assert DeckRehearsals().current(deck).slides[0].seconds == 9.0
    assert Rehearsal.read(kept).deck == str(deck)
    assert time.time() - kept.stat().st_mtime < DAY


def test_opening_a_deck_counts_as_using_its_times(tmp_path):
    deck = tmp_path / "talk.md"
    kept = _rehearsed(deck)
    _age(kept, 100)
    DeckRehearsals().current(deck)
    deck.unlink()
    assert session.prune_rehearsals() == []


def test_a_launch_clears_all_three(monkeypatch):
    pytest.importorskip("gi")
    from presence import open_controller as module
    called = []
    for name in ("prune_recovery_files", "prune_logos", "prune_rehearsals"):
        monkeypatch.setattr(module, name, lambda name=name: called.append(name) or [])
    monkeypatch.setattr(module.OpenController, "_recovery_swept", False)
    module.OpenController._sweep_recovery_once(None)
    assert len(called) == 3
