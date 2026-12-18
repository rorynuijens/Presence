"""
test_rehearsal.py — a rehearsal measures each slide, and the times find
their slides again (v1.5).

A time belongs to a slide, not to a position: moving a slide, or inserting
one before it, must not hand its time to a neighbour.  So each slide is filed
under its own text, and an edited slide is found by its title when that
title names one slide only.
"""
from presence.slides.rehearsal import (MIN_SECONDS, Rehearsal, SlideTime,
                                       deck_slides, format_seconds, slide_key)

DECK = "# One\n\nwords\n\n---\n\n# Two\n\nmore\n\n^^^\n\nscript\n\n---\n\n# Three\n"


def _rehearsed(times):
    return Rehearsal().merged(deck_slides(DECK), times)


def test_a_time_follows_its_slide_when_slides_move():
    r = _rehearsed([10.0, 20.0, 30.0])
    moved = "# Three\n\n---\n\n# One\n\nwords\n\n---\n\n# Two\n\nmore\n\n^^^\n\nscript\n"
    assert r.times_for(deck_slides(moved)) == [30.0, 10.0, 20.0]


def test_a_new_slide_has_no_time_and_takes_none_from_its_neighbours():
    r = _rehearsed([10.0, 20.0, 30.0])
    grown = "# New\n\n---\n\n" + DECK
    assert r.times_for(deck_slides(grown)) == [None, 10.0, 20.0, 30.0]


def test_an_edited_slide_is_found_by_a_title_that_names_it_alone():
    r = _rehearsed([10.0, 20.0, 30.0])
    edited = DECK.replace("more", "more, fixed")
    assert r.times_for(deck_slides(edited)) == [10.0, 20.0, 30.0]


def test_a_shared_title_is_no_evidence():
    deck = "# Same\n\na\n\n---\n\n# Same\n\nb\n"
    r = Rehearsal().merged(deck_slides(deck), [5.0, 7.0])
    edited = "# Same\n\na!\n\n---\n\n# Same\n\nb!\n"
    assert r.times_for(deck_slides(edited)) == [None, None]


def test_whitespace_is_not_an_edit():
    assert slide_key("# One\n\nwords", "") == slide_key("# One\n  words  ", "")


def test_rehearsing_half_keeps_the_other_half():
    r = _rehearsed([10.0, 20.0, 30.0])
    again = r.merged(deck_slides(DECK), [None, 25.0, None])
    assert again.times_for(deck_slides(DECK)) == [10.0, 25.0, 30.0]


def test_a_slide_no_longer_in_the_deck_is_dropped():
    r = _rehearsed([10.0, 20.0, 30.0])
    smaller = "# One\n\nwords\n"
    again = r.merged(deck_slides(smaller), [None])
    assert [s.title for s in again.slides] == ["One"]


def test_it_survives_the_disk(tmp_path):
    r = _rehearsed([10.04, None, 30.0])
    r.write(tmp_path / "a" / "deck.json")
    back = Rehearsal.read(tmp_path / "a" / "deck.json")
    assert back.times_for(deck_slides(DECK)) == [10.0, None, 30.0]
    assert back.recorded


def test_a_damaged_file_is_an_empty_rehearsal(tmp_path):
    (tmp_path / "x.json").write_text("{not json")
    assert Rehearsal.read(tmp_path / "x.json").slides == []
    assert Rehearsal.read(tmp_path / "missing.json") is None
    assert Rehearsal.from_json('{"slides": [{"key": 1}]}').slides == []


def test_formatting():
    assert format_seconds(52.4) == "0:52"
    assert format_seconds(725) == "12:05"
    assert MIN_SECONDS > 0


# ── Where a document's rehearsal is kept ──────────────────────────────────────

def test_a_saved_deck_keeps_its_rehearsal_across_windows(tmp_path):
    from presence.rehearsals import DeckRehearsals
    deck = tmp_path / "talk.md"
    deck.write_text(DECK)
    DeckRehearsals().record(deck, DECK, [10.0, 20.0, 30.0])
    assert DeckRehearsals().times_for(deck, DECK) == [10.0, 20.0, 30.0]


def test_undo_puts_back_what_was_there(tmp_path):
    from presence.rehearsals import DeckRehearsals
    deck = tmp_path / "talk.md"
    deck.write_text(DECK)
    store = DeckRehearsals()
    first = store.record(deck, DECK, [10.0, 20.0, 30.0])
    assert first is None
    second = store.record(deck, DECK, [11.0, None, None])
    store.restore(deck, second)
    assert DeckRehearsals().times_for(deck, DECK) == [10.0, 20.0, 30.0]
    store.restore(deck, first)
    assert DeckRehearsals().times_for(deck, DECK) == [None, None, None]


def test_a_draft_rehearsed_before_its_first_save_keeps_its_times(tmp_path):
    from presence.rehearsals import DeckRehearsals
    store = DeckRehearsals()
    store.record(None, DECK, [10.0, 20.0, 30.0])
    deck = tmp_path / "talk.md"
    deck.write_text(DECK)
    assert store.times_for(deck, DECK) == [10.0, 20.0, 30.0]
    # …and it was written down under the new name.
    assert DeckRehearsals().times_for(deck, DECK) == [10.0, 20.0, 30.0]


def test_the_rehearsal_is_kept_outside_the_deck_folder(tmp_path):
    from presence.rehearsals import DeckRehearsals
    folder = tmp_path / "my-talk"
    folder.mkdir()
    deck = folder / "talk.md"
    deck.write_text(DECK)
    DeckRehearsals().record(deck, DECK, [10.0, 20.0, 30.0])
    assert sorted(p.name for p in folder.iterdir()) == ["talk.md"]
