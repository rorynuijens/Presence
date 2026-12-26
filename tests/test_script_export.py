"""
test_script_export.py — The speaker notes on their own, as a text file.

Export › Script… writes each slide's title and its ``^^^`` notes, as Markdown
or as plain text.  It is read off the text in the editor, not off a build,
so an unsaved edit is in it and nothing has to be built first.
"""


import pytest

from presence.model import parse_deck
from presence.slides.script_export import (MARKDOWN, PLAIN, plain_text,
                                           script_of, slide_label)

DECK = """---
title: Field notes
---
# Field notes

^^^
Welcome **everyone**. This is [our site](https://example.com).

---

# Results

- one
+++
- two

^^^
<!-- class: quote -->
1. Start with *the chart*.
2. Then the table:
  - mention `p < 0.05`
  - and ![a cat](cat.png)

```
code line
```

---

## No script here

---

Body with no heading

^^^
Last words,
wrapped.
"""


def test_markdown_keeps_the_notes_as_written():
    out = script_of(parse_deck(DECK), MARKDOWN)
    assert out == """# Field notes

## Slide 1 · Field notes

Welcome **everyone**. This is [our site](https://example.com).

## Slide 2 · Results

1. Start with *the chart*.
2. Then the table:
  - mention `p < 0.05`
  - and ![a cat](cat.png)

```
code line
```

## Slide 3 · No script here

## Slide 4

Last words,
wrapped.
"""


def test_plain_text_takes_the_marks_out():
    out = script_of(parse_deck(DECK), PLAIN)
    assert out == """Field notes

Slide 1 · Field notes

Welcome everyone. This is our site.

Slide 2 · Results

1. Start with the chart.
2. Then the table:
  • mention p < 0.05
  • and a cat

code line

Slide 3 · No script here

Slide 4

Last words, wrapped.
"""
    for mark in ("**", "](", "`", "<!--", "#"):
        assert mark not in out


def test_every_slide_is_listed_even_without_notes():
    deck = parse_deck("# A\n\n---\n\n# B\n\n---\n\n# C\n\n^^^\nonly here\n")
    out = script_of(deck, PLAIN, fallback_title="talk")
    assert out.splitlines()[0] == "talk"
    assert [ln for ln in out.splitlines() if ln.startswith("Slide")] == [
        "Slide 1 · A", "Slide 2 · B", "Slide 3 · C"]


def test_the_title_falls_back_to_the_documents_name():
    assert script_of(parse_deck("# A\n"), fallback_title="lecture-3") \
        .startswith("# lecture-3\n")


def test_a_slide_without_a_title_is_just_its_number():
    assert slide_label(3, "Slide 4") == "Slide 4"
    assert slide_label(3, "") == "Slide 4"
    assert slide_label(0, "Hello") == "Slide 1 · Hello"


def test_a_list_stays_on_consecutive_lines_and_paragraphs_do_not():
    assert plain_text("Intro.\n\n- a\n- b\n\nOutro.") == "Intro.\n\n• a\n• b\n\nOutro."


# ── The export itself ─────────────────────────────────────────────────────────

gi = pytest.importorskip("gi")
from tests.test_export_controller import _drain_idle, answer, controller  # noqa: E402


@pytest.mark.parametrize("form, suffix", [(MARKDOWN, ".md"), (PLAIN, ".txt")])
def test_the_file_is_written_from_the_editor_without_a_build(tmp_path, form,
                                                             suffix):
    exports, win = controller("# Unsaved edit\n\n^^^\nSay *this*.\n")
    chosen = answer(exports, tmp_path / "talk-script", suffix=suffix)
    exports.write_script(chosen[0], form)
    _drain_idle()

    written = (tmp_path / f"talk-script{suffix}").read_text(encoding="utf-8")
    assert "Unsaved edit" in written
    assert ("Say *this*." if form == MARKDOWN else "Say this.") in written
    assert win.converts == 0 and win.deferred == []
    assert win.toasts == [f"Exported “talk-script{suffix}”"]


def test_a_file_that_cannot_be_written_is_reported(tmp_path):
    exports, win = controller("# A\n")
    exports.write_script(tmp_path / "no-such-folder" / "s.md", MARKDOWN)
    _drain_idle()
    assert win.toasts and win.toasts[0].startswith("Could not export “s.md”")


def test_the_suggested_name_follows_the_document(tmp_path, monkeypatch):
    exports, win = controller("# A\n")
    win.documents.file_path = tmp_path / "keynote.md"
    asked = {}
    monkeypatch.setattr(exports, "_ask_save_path",
                        lambda **kw: asked.update(kw))
    exports._choose_script_path(PLAIN)
    assert asked["initial_name"] == "keynote-script.txt"
    assert asked["suffix"] == ".txt"
    exports._choose_script_path(MARKDOWN)
    assert asked["initial_name"] == "keynote-script.md"
