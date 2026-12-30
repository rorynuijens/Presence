"""
test_skipping.py — Sections, and slides the talk leaves out (0036).

What skipped means has to be the same everywhere, so it is asked here of every
place that shows, counts or hands over slides.
"""

import logging

import pytest

from presence.model import parse_deck
from presence.slides import slide_ops
from presence.slides.diagnostics import build_warnings
from presence.slides.handout import build_handout_html
from presence.slides.html import deck_to_html
from presence.slides.script import deck_schedule
from presence.slides.script_export import script_of
from presence.slides.splitter import (infer_slide_title, is_title_slide,
                                      plain_words)

DECK = """# The talk

---

## What is in it

<!-- agenda -->

---

# One

First words here

---

<!-- skip -->

## Backup

Only when asked

^^^

Backup script

---

# Two

<!-- skip: section -->

---

## Inside two

---

# Three

---

## The end
"""


# ── What the deck says ────────────────────────────────────────────────────────

def test_a_section_runs_to_the_next_one():
    assert parse_deck(DECK).section_starts == (None, None, 2, 2, 4, 4, 6, 6)


def test_a_slide_and_a_section_are_skipped():
    deck = parse_deck(DECK)
    assert deck.skipped == {3, 4, 5}
    assert [s.index for s in deck.talk] == [0, 1, 2, 6, 7]
    assert [s.index for s in deck.running_order] == [0, 1, 2, 6, 7, 3, 4, 5]
    assert deck.sections == ("One", "Three")


@pytest.mark.parametrize("text", [
    "```\n<!-- skip -->\n```", "    <!-- skip -->", "words\n\n^^^\n\n<!-- skip -->",
    "Say <!-- skip --> here", "<!-- skipped -->", "no skip"])
def test_what_is_not_a_mark_skips_nothing(text):
    assert parse_deck(f"# T\n\n---\n\n## A\n\n{text}").skipped == frozenset()


def test_the_mark_is_never_on_the_slide_and_moves_no_line():
    slide = parse_deck("<!-- skip -->\n## A\n\nwords").slides[0]
    assert slide.cleaned == "\n## A\n\nwords"


def test_a_skipped_slide_is_the_same_slide():
    plain = parse_deck("## A\n\nwords\n\n^^^\n\nscript").slides[0]
    skipped = parse_deck("<!-- skip -->\n\n## A\n\nwords\n\n^^^\n\nscript").slides[0]
    assert (skipped.key, skipped.rehearsal_key) == (plain.key, plain.rehearsal_key)


def test_the_time_is_the_talks():
    deck = parse_deck(DECK)
    assert deck.timing().words == sum(s.timing().words for s in deck.talk)


def test_steps_on_a_skipped_slide_are_nothing_to_ask_about():
    assert not parse_deck("# T\n\n---\n\n<!-- skip -->\n\na\n\n+++\n\nb").has_steps


def test_a_picture_side_does_not_count_a_skipped_slide():
    pic = "![a](a.png)\n\nwords"
    deck = parse_deck(f"{pic}\n\n---\n\n<!-- skip -->\n\n{pic}\n\n---\n\n{pic}")
    assert deck.side_ordinals[2] == 1


# ── The page and the PDF ──────────────────────────────────────────────────────

def test_the_page_has_the_talk_first_and_an_export_nothing_else():
    deck = parse_deck(DECK)
    page, info = deck_to_html(deck, "", None)
    order = [page.index(f'data-slide-index="{i}"') for i in (0, 1, 2, 6, 7, 3, 4, 5)]
    assert order == sorted(order)
    assert [i for i, one in enumerate(info) if one.get("skipped")] == [3, 4, 5]
    assert "skip" not in page

    page, _info = deck_to_html(deck, "", None, with_skipped=False)
    assert "Backup" not in page and "Inside two" not in page
    assert "The end" in page


def test_the_numbers_are_the_talks():
    with_it, _ = deck_to_html(parse_deck(DECK), "", None, with_skipped=False)
    parts = DECK.split("\n---\n")
    without, _ = deck_to_html(
        parse_deck("\n---\n".join(parts[i] for i in (0, 1, 2, 6, 7))), "", None)

    def numbers(page):
        import re
        return re.findall(r'class="slide-number"[^>]*>([^<]*)<', page)
    assert numbers(with_it) == numbers(without) != []


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    pytest.importorskip("weasyprint")
    from presence.slides.build import build_deck
    from presence.slides.render_context import AppDefaults, RenderContexts
    from presence.slides.sources import SourcePolicy
    from tests.in_process import InProcess
    folder = tmp_path_factory.mktemp("deck")
    deck = parse_deck(DECK + "\n\nfirst\n\n+++\n\nthen\n")
    look = RenderContexts(None).resolve(
        {}, folder, AppDefaults("light", "16:9", None))
    return build_deck(deck, look, SourcePolicy(folder), str(folder),
                      worker=InProcess(), thumbnails=True)


def _words(pdf: bytes) -> list[str]:
    pytest.importorskip("gi")
    import gi
    gi.require_version("Poppler", "0.18")
    from gi.repository import GLib, Poppler
    doc = Poppler.Document.new_from_bytes(GLib.Bytes.new(pdf), None)
    return [doc.get_page(i).get_text() for i in range(doc.get_n_pages())]


def test_the_pdf_to_hand_over_has_no_skipped_slide(built):
    talk, stage = _words(built.pdf), _words(built.stage_pdf)
    assert len(talk) == 6 and len(stage) == 9
    assert not any("Backup" in page or "Inside two" in page for page in talk)
    # Every slide of the talk is on the same page in both.
    assert stage[:6] == talk


def test_every_slide_knows_its_page(built):
    stage = _words(built.stage_pdf)
    assert [info["page_index"] for info in built.slide_info] == [
        0, 1, 2, 6, 7, 8, 3, 5]
    assert built.slide_info[7]["step_pages"] == [4, 5]
    assert "Backup" in stage[built.slide_info[3]["page_index"]]
    assert all(built.thumbnails)
    assert not any(info["clipped"] for info in built.slide_info)
    assert "Backup" not in built.html


def test_a_deck_that_skips_nothing_has_one_pdf(tmp_path):
    pytest.importorskip("weasyprint")
    from presence.slides.build import build_deck
    from presence.slides.render_context import AppDefaults, RenderContexts
    from presence.slides.sources import SourcePolicy
    from tests.in_process import InProcess
    look = RenderContexts(None).resolve(
        {}, tmp_path, AppDefaults("light", "16:9", None))
    out = build_deck(parse_deck("# A"), look, SourcePolicy(tmp_path),
                     str(tmp_path), worker=InProcess())
    assert out.stage_pdf is out.pdf


def test_the_command_line_leaves_them_out_and_says_so(tmp_path, caplog):
    pytest.importorskip("weasyprint")
    from presence.slides.convert import convert
    src = tmp_path / "talk.md"
    src.write_text(DECK, encoding="utf-8")
    with caplog.at_level(logging.INFO):
        convert(src, tmp_path / "talk.pdf", "light", None, None, True)
    assert len(_words((tmp_path / "talk.pdf").read_bytes())) == 5
    assert "Backup" not in (tmp_path / "talk_index.html").read_text()
    assert "Skipping 3" in caplog.text


def test_a_deck_with_nothing_left_says_why(tmp_path):
    from presence.slides.convert import convert
    src = tmp_path / "talk.md"
    src.write_text("<!-- skip -->\n\n# A", encoding="utf-8")
    with pytest.raises(ValueError, match="Every slide is skipped"):
        convert(src, tmp_path / "talk.pdf", "light", None, None, False)


# ── The other exports ─────────────────────────────────────────────────────────

def test_the_handout_and_the_script_count_the_talk():
    deck = parse_deck(DECK)
    _page, info = deck_to_html(deck, "", None)
    pngs = [f"png{i}".encode() for i in range(len(info))]
    page = build_handout_html(info, pngs, {})
    assert "Backup" not in page and "Slide 5 · The end" in page
    script = script_of(deck)
    assert "Backup" not in script and "Slide 5 · The end" in script


def test_an_untitled_slide_is_called_by_its_number_in_the_talk():
    deck = parse_deck("# T\n\n---\n\n<!-- skip -->\n\na\n\n---\n\nb")
    assert "## Slide 2\n" in script_of(deck)
    assert deck_to_html(deck, "", None)[1][2]["title"] == "Slide 2"


def test_a_skipped_slide_takes_no_time():
    info = [{"notes": "one two"}, {"notes": "a b c " * 90, "skipped": True},
            {"notes": "one two"}]
    ends = deck_schedule(info)
    assert ends[1] == ends[0]
    assert deck_schedule([{}, {"skipped": True}, {}], target_secs=60) == [30, 30, 60]


# ── What is said about it ─────────────────────────────────────────────────────

def test_skipping_a_section_that_is_not_there_is_said():
    deck = parse_deck("# T\n\n---\n\n<!-- skip: section -->\n\n## Not one")
    assert deck.skipped == frozenset()
    said = build_warnings(deck_to_html(deck, "", None)[1])
    assert len(said) == 1 and said[0].startswith("Slide 2 asks to skip")


def test_an_agenda_of_skipped_sections_says_why_it_is_empty():
    deck = parse_deck("# T\n\n---\n\n<!-- agenda -->\n\n---\n\n"
                      "# One\n\n<!-- skip: section -->")
    said = build_warnings(deck_to_html(deck, "", None)[1])
    assert said == ["The agenda on slide 2 is empty: every section is skipped."]


# ── Writing the mark ──────────────────────────────────────────────────────────

@pytest.mark.parametrize("toggle,index,skipped", [
    (slide_ops.toggle_skip, 1, {1}),
    (slide_ops.toggle_skip_section, 2, {1, 2}),       # from inside the section
])
def test_the_menu_writes_the_mark_and_takes_it_off(toggle, index, skipped):
    text = "# T\n\n---\n\n# One\n\nwords\n\n^^^\n\n<!-- skip -->\n\n---\n\n## In\n"
    on = slide_ops.apply_edit(text, toggle(text, index))
    assert parse_deck(on).skipped == skipped
    assert slide_ops.apply_edit(on, toggle(on, index)) == text


def test_there_is_no_section_to_skip_before_the_first():
    assert slide_ops.toggle_skip_section("# T\n\n---\n\n## A", 1) is None


# ── Fixes #99 to #101 ─────────────────────────────────────────────────────────

@pytest.mark.parametrize("heading,name", [
    ("my_file_name", "my_file_name"),
    ("a * b * c", "a * b * c"),
    ("**Bold** and _soft_", "Bold and soft"),
    ("`a_b_c`", "a_b_c"),
    ("~~old~~ [new](https://x.org)", "old new"),
    (r"\*not bold\*", "*not bold*"),
    ("Fish &amp; chips", "Fish & chips"),
])
def test_a_heading_is_named_as_the_slide_shows_it(heading, name):
    assert infer_slide_title(f"## {heading}", "") == name
    from presence.slides.renderer import render_slide_content
    import html
    import re
    shown = re.sub(r"<[^>]+>", "", render_slide_content(f"## {heading}"))
    assert html.unescape(shown).strip() == name


def test_a_link_by_name_is_its_words():
    assert plain_words("See [this][x]", "## See [this][x]\n\n[x]: http://a.b") == "See this"


@pytest.mark.parametrize("more", [
    "1) one\n2) two", " - one\n - two", "    code", "a | b\n--|--\n1 | 2",
    "- one", "> quote", "```\ncode\n```", "![a](a.png)", "#### Deep"])
def test_a_slide_with_more_than_a_heading_and_words_is_no_cover(more):
    assert not is_title_slide(f"# Title\n\n{more}", 0)


@pytest.mark.parametrize("text", [
    "# Title", "Title\n=====\n\nwords", "# Title\n\n## Under it\n\nwords",
    "<!-- theme: dark -->\n\n# Title", "<!-- skip -->\n\n# Title"])
def test_a_cover_is_still_one(text):
    assert is_title_slide(text, 0)


def test_the_script_of_the_cover_does_not_change_the_numbers():
    plain = parse_deck("# T\n\n^^^\n\nwords\n\n---\n\n## A")
    listed = parse_deck("# T\n\n^^^\n\n- one\n- two\n\n---\n\n## A")
    assert plain.first_is_title and listed.first_is_title
