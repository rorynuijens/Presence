"""
test_strip_sections.py — Sections and skipped slides, in the strip and on stage.
"""

import pytest

gi = pytest.importorskip("gi")

from presence.model import parse_deck

DECK = ("# Cover\n\n---\n\n# One\n\n---\n\n## A\n\n---\n\n## B\n\n---\n\n"
        "# Two\n\n---\n\n## C\n")


@pytest.fixture
def strip(gtk):
    from presence.sidebar import Sidebar
    bar = Sidebar()
    bar.update_from_deck(parse_deck(DECK))
    return bar


def _shown(bar):
    return [i for i, row in enumerate(bar._rows) if row.get_visible()]


def test_the_slides_of_a_section_are_indented_and_no_others(strip):
    assert [r._indent.get_visible() for r in strip._rows] == [
        False, False, True, True, False, True]
    assert [r._fold_btn.get_visible() for r in strip._rows] == [
        False, True, False, False, True, False]


def test_a_deck_without_sections_has_neither(strip):
    strip.update_from_deck(parse_deck("# Cover\n\n---\n\n## A\n\n---\n\n## B"))
    assert not any(r._indent.get_visible() or r._fold_btn.get_visible()
                   for r in strip._rows)
    widths = {r._picture.get_size_request().width for r in strip._rows}
    assert widths == {strip.thumbnail_width}


def test_a_section_folds_from_any_of_its_slides(strip):
    strip.scroll_to_index(3)
    strip._rows[3].activate_action("slide.fold", None)
    assert _shown(strip) == [0, 1, 4, 5]
    assert strip.selected_index() == 1              # where the cursor's slide is
    strip._rows[1]._fold_btn.emit("clicked")
    assert _shown(strip) == [0, 1, 2, 3, 4, 5]


def test_a_fold_stays_with_its_section(strip):
    strip.fold(4, True)
    strip.update_from_deck(parse_deck("# Cover\n\n---\n\n## New\n\n---\n\n"
                                      + DECK.partition("---\n\n")[2]))
    assert _shown(strip) == [0, 1, 2, 3, 4, 5]
    assert strip._rows[5].folded


def test_the_cursor_in_a_fold_selects_the_section(strip):
    strip.fold(1, True)
    strip.scroll_to_index(3)
    assert strip.selected_index() == 1 and _shown(strip) == [0, 1, 4, 5]


def test_a_slide_that_moves_into_a_fold_is_shown(strip):
    strip.fold(1, True)
    strip.focus_slide(2)
    assert _shown(strip) == [0, 1, 2, 3, 4, 5]


def test_a_drop_below_a_folded_section_goes_after_all_of_it(strip):
    heard = []
    strip.connect("slides-reordered", lambda _s, a, b: heard.append((a, b)))
    strip.fold(1, True)
    strip.drop_on(5, strip._rows[1], below=True)
    assert heard == [(5, 4)]


def test_adding_after_a_folded_section_goes_after_all_of_it(strip):
    heard = []
    strip.connect("slide-insert-after", lambda _s, i: heard.append(i))
    strip.scroll_to_index(1)
    strip.fold(1, True)
    strip._add_btn.emit("clicked")
    assert heard == [3] and 3 in _shown(strip)


def test_a_folded_section_opens_before_its_first_slide_goes(strip):
    strip.fold(1, True)
    strip._rows[1].activate_action("slide.delete", None)
    assert not strip._rows[1].folded


def test_a_skipped_slide_says_so(strip):
    strip.update_from_deck(parse_deck(DECK.replace("## A", "<!-- skip -->\n\n## A")))
    row = strip._rows[2]
    assert row._skipped_badge.get_visible()
    assert row._picture.get_opacity() < 0.5
    assert "Skipped" in row.spoken()
    assert row._menu_actions["skip"].get_state().get_boolean()
    assert row._menu_actions["skip"].get_enabled()


def test_one_skipped_with_its_section_is_put_back_with_it(strip):
    strip.update_from_deck(parse_deck(
        DECK.replace("# One", "<!-- skip: section -->\n\n# One")))
    row = strip._rows[2]
    assert not row._menu_actions["skip"].get_enabled()
    assert row._menu_actions["skip-section"].get_state().get_boolean()
    assert not strip._rows[4]._menu_actions["skip-section"].get_state().get_boolean()
    assert not strip._rows[0]._menu_actions["skip-section"].get_enabled()


def test_the_menu_skips_in_the_text_and_undo_puts_it_back(app_factory):
    from presence.window import MainWindow
    win = MainWindow(application=app_factory())
    win.editor.set_text(DECK)
    win.clock.document_replaced(DECK)
    win.sidebar._rows[2].activate_action("slide.skip", None)
    assert parse_deck(win.editor.get_text()).skipped == {2}
    assert win.sidebar._rows[2]._skipped_badge.get_visible()
    win.sidebar._rows[3].activate_action("slide.skip-section", None)
    assert parse_deck(win.editor.get_text()).skipped == {1, 2, 3}
    win.editor.undo()
    win.editor.undo()
    assert win.editor.get_text() == DECK
    win.close()


# ── On stage ──────────────────────────────────────────────────────────────────

def _info(kinds):
    """One slide per letter: "t" in the talk, "s" skipped, "T" with two steps."""
    order = sorted(range(len(kinds)), key=lambda i: kinds[i] == "s")
    out, page = [{} for _ in kinds], 0
    for i in order:
        pages = [page, page + 1] if kinds[i] == "T" else [page]
        page += len(pages)
        out[i] = {"title": f"S{i}", "notes": "", "page_index": pages[-1],
                  "step_pages": pages}
        if kinds[i] == "s":
            out[i]["skipped"] = True
    return out


def test_the_talk_walks_past_a_skipped_slide(gtk):
    from presence.presenter.stops import Route
    route = Route(_info("tsTt"))
    assert route.stops == [(0, 0), (2, 0), (2, 1), (3, 0), (1, 0)]
    assert route.pages == [0, 1, 2, 3, 4]
    assert [route.after(p) for p in range(4)] == [1, 2, 3, 3]
    assert [route.before(p) for p in range(4)] == [0, 0, 1, 2]


def test_a_side_step_goes_on_from_where_the_talk_was(gtk):
    from presence.presenter.stops import Route
    route = Route(_info("tsTt"))
    route.arrive(1)
    route.arrive(4)                                 # the skipped one
    assert route.slide == 2
    assert (route.after(4), route.before(4)) == (2, 1)
    assert (route.slide_after(4), route.slide_before(4)) == (3, 1)


def test_from_a_backup_after_the_last_slide_next_returns_to_it(gtk):
    from presence.presenter.stops import Route
    route = Route(_info("tts"))
    route.arrive(1)
    route.arrive(2)
    assert route.after(2) == 1


def test_the_presenter_counts_the_talk(gtk):
    from presence.presenter import PresenterWindow
    win = PresenterWindow(html_uri="", slide_info=_info("tstt"),
                          thumbnails=[None] * 4, parent_window=None,
                          rehearse=True)
    win._go_to(2)
    assert win._counter_label.get_text() == "2 / 3"
    win._go_to(1)
    assert win._counter_label.get_text() == "Skipped"
    assert (win._progress._current, win._progress._n_slides) == (1, 3)
    win._next()
    assert win._current == 3
    win._open_overview()
    assert [s._caption.get_label() for s in win._overview.slides] == [
        "1  S0", "Skipped · S1", "2  S2", "3  S3"]
    script = win._script.get_buffer().props.text
    assert script.index("3 · S3") < script.index("Skipped · S1")
    win.close()


def test_the_pace_during_a_skipped_slide_is_the_talks(gtk):
    from presence.presenter.timer import TalkTimer
    info = _info("tst")
    for one in info:
        one["notes"] = "word " * 110
    timer = TalkTimer()
    timer.load(info, 110, 0, [60.0, None, 60.0])
    timer.move_to(2)
    timer.move_to(1)
    timer.elapsed = 90
    timer._update_pace()
    assert timer._pace_label.get_text() == "on pace · as rehearsed"
