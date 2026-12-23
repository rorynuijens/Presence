"""
test_editor_spelling.py — The editor keeps the spell checker to prose.

Whether a word gets an underline is libspelling's and the dictionary's call,
and a test machine may have no dictionary; what is Presence's is which text is
marked "do not check" and which language the checker is told, so that is what
is asserted.
"""

import pytest

from presence.editor import Editor
from presence.editor import spelling
from presence.editor.spelling import NO_SPELL_TAG

pytestmark = pytest.mark.skipif(not spelling.SPELLING_AVAILABLE,
                                reason="libspelling is not installed")

DECK = ("---\nlang: tr\n---\n\n# Merhaba\n\nOrdinary words.\n\n"
        "```\nqwxz\n```\n\nand `plugh` here ![a barn](barn.jpg){left}\n")


@pytest.fixture
def ed(gtk):
    e = Editor()
    if not e.spellcheck_available:
        pytest.skip("no spelling provider on this machine")
    e.set_text(DECK)
    e.rescan()
    return e


def _marked(ed) -> list:
    buf = ed._buffer
    tag = buf.get_tag_table().lookup(NO_SPELL_TAG)
    out, it = [], buf.get_start_iter()
    if it.starts_tag(tag) or it.has_tag(tag):
        pass
    start = None
    for i in range(buf.get_char_count() + 1):
        it = buf.get_iter_at_offset(i)
        on = it.has_tag(tag) and not it.is_end()
        if on and start is None:
            start = i
        elif not on and start is not None:
            out.append(buf.get_text(buf.get_iter_at_offset(start), it, True))
            start = None
    return out


def test_what_is_not_prose_is_marked_and_prose_is_not(ed):
    marked = "".join(_marked(ed))
    for skipped in ("lang: tr", "qwxz", "plugh", "barn.jpg", "{left}"):
        assert skipped in marked
    for prose in ("Merhaba", "Ordinary words", "a barn"):
        assert prose not in marked


def test_the_checker_is_told_the_decks_language(ed):
    assert ed.spelling.language == "tr"


def test_changing_lang_changes_the_language_at_the_next_settle(ed):
    ed.set_text(DECK.replace("lang: tr", "lang: de"))
    ed.rescan()
    assert ed.spelling.language == "de"


def test_a_new_code_span_is_marked_once_the_writer_pauses(ed):
    ed.set_text("hello world\n")
    ed.rescan()
    assert _marked(ed) == []
    ed.set_text("hello `zork` world\n")
    ed.rescan()
    assert _marked(ed) == ["`zork`"]


def test_an_unchanged_deck_is_not_re_tagged_on_every_pause(ed, monkeypatch):
    removed = []
    real = ed._buffer.remove_tag

    def spy(tag, *rest):
        removed.append(tag.props.name)
        return real(tag, *rest)

    monkeypatch.setattr(ed._buffer, "remove_tag", spy, raising=False)
    ed.rescan()
    ed.rescan()
    assert NO_SPELL_TAG not in removed


def test_the_tag_is_moved_when_the_ranges_change(ed, monkeypatch):
    removed = []
    real = ed._buffer.remove_tag
    monkeypatch.setattr(ed._buffer, "remove_tag",
                        lambda tag, *r: (removed.append(tag.props.name),
                                         real(tag, *r))[1], raising=False)
    ed.set_text(DECK + "\nmore `code`\n")
    ed.rescan()
    assert NO_SPELL_TAG in removed


def test_the_context_menu_carries_the_spelling_suggestions(ed):
    menu = ed._view.get_extra_menu()
    assert menu.get_n_items() >= 2


def test_an_editor_with_no_libspelling_still_works(gtk, monkeypatch):
    monkeypatch.setattr(spelling, "SPELLING_AVAILABLE", False)
    e = Editor()
    e.set_text(DECK)
    e.rescan()
    assert not e.spellcheck_available


def test_gtksource_reads_the_marked_text_as_a_no_spell_check_class(ed):
    """The contract with libspelling: it asks the buffer for this class."""
    buf = ed._buffer
    code = DECK.index("plugh") + 1
    prose = DECK.index("Ordinary") + 1
    assert buf.iter_has_context_class(buf.get_iter_at_offset(code), "no-spell-check")
    assert not buf.iter_has_context_class(buf.get_iter_at_offset(prose), "no-spell-check")
