"""
test_writing.py — 1.21: the formatting keys, new slides and long decks.

*  Bold, italic, strikethrough and code take their marks away again (I28).
*  The toolbar and the strip add a slide the same way (I29).
*  A pause in typing costs what changed, not the length of the deck (I30).
*  A filter keeps what is clear clear, and the photo's colour profile (#58).
*  Exporting images asks before it replaces any (#59).
*  The picture panel edits the picture the cursor is on (#60).
"""
import base64
from io import BytesIO

import pytest
from PIL import Image, ImageCms

from presence.editor.formatting import closes_here, toggle
from presence.slides import script
from presence.slides.image_effects import apply_img_effects

pytest.importorskip("gi")
from tests.test_export_controller import (                        # noqa: E402
    _drain_idle, controller, drawing)


# ── I28: the same key again ───────────────────────────────────────────────────

def press(marked: str, mark: str) -> str:
    """*marked*, whose selection is between [ and ], after a press of *mark*."""
    start, end = marked.index("["), marked.index("]") - 1
    text = marked.replace("[", "").replace("]", "")
    edit = toggle(text, start, end, mark)
    out = text[:edit.start] + edit.text + text[edit.end:]
    a, b = edit.words
    return f"{out[:a]}[{out[a:b]}]{out[b:]}"


@pytest.mark.parametrize("mark", ["**", "*", "~~", "`"])
def test_a_second_press_gives_back_what_was_there(mark):
    once = press("a [word] here", mark)
    assert once == f"a {mark}[word]{mark} here"
    assert press(once, mark) == "a [word] here"
    # The marks can be in the selection too.
    assert press(f"a [{mark}word{mark}] here", mark) == "a [word] here"


@pytest.mark.parametrize("before, mark, after", [
    ("**[word]**", "*", "***[word]***"),            # bold, then italic as well
    ("***[word]***", "*", "**[word]**"),
    ("***[word]***", "**", "*[word]*"),
    ("*[word]*", "**", "***[word]***"),
    ("*a [**b**] c*", "**", "*a [b] c*"),
    ("[**a** and **b**]", "**", "**[a and b]**"),   # one piece, then none
    ("[**a** and b]", "**", "**[a and b]**"),
    ("[*a **b** c*]", "*", "[a **b** c]"),
    ("[word ]", "**", "**[word]** "),               # "**word **" is not bold
    ("``[a]``", "`", "[a]"),
    ("[5*3]", "*", "*[5*3]*"),                      # a sum keeps its star
    ("[2 * 3 * 4]", "*", "*[2 * 3 * 4]*"),
    (r"[\*note\*]", "*", r"*[\*note\*]*"),
    ("* [item]", "*", "* *[item]*"),
])
def test_marks_are_counted_not_guessed(before, mark, after):
    assert press(before, mark) == after


def test_only_the_end_of_a_marked_piece_is_stepped_over():
    assert closes_here("a **word** b", 8, "**")
    assert not closes_here("a **word** b", 2, "**")     # its beginning
    assert not closes_here("a **word** b", 8, "*")
    assert not closes_here("a word", 3, "**")


@pytest.fixture
def editor(gtk):
    from presence.editor import Editor
    return Editor()


def _select(editor, words: str) -> None:
    buf, at = editor._buffer, editor.get_text().index(words)
    buf.select_range(buf.get_iter_at_offset(at),
                     buf.get_iter_at_offset(at + len(words)))


def test_the_key_can_be_pressed_twice_in_a_row(editor):
    editor.set_text("one two three")
    _select(editor, "two")
    editor.bold()
    assert editor.get_text() == "one **two** three"
    editor.bold()
    assert editor.get_text() == "one two three"
    editor.undo()                                       # each is one step
    assert editor.get_text() == "one **two** three"


def test_with_nothing_selected_there_is_a_word_to_type_over(editor):
    editor.bold()
    assert editor.get_text() == "**bold text**"
    editor._buffer.delete_selection(True, True)
    editor._buffer.insert_at_cursor("mine")
    editor.bold()                                       # done with bold
    editor._buffer.insert_at_cursor(" and")
    assert editor.get_text() == "**mine** and"


# ── I29: one way to add a slide ───────────────────────────────────────────────

class SlideWindow:
    """The little of the window that SlideController asks for."""

    def __init__(self, editor):
        from unittest.mock import MagicMock
        self.editor, self.clock = editor, MagicMock()
        self.mark_modified = self.show_toast = MagicMock()


def test_the_toolbar_adds_a_slide_where_the_strip_does(editor):
    from presence.sidebar import Sidebar
    from presence.slide_controller import SlideController
    deck = "# One\n\nfirst words\n\n---\n\n# Two\n"
    strip = Sidebar()
    slides = SlideController(SlideWindow(editor))
    slides.attach(strip, editor)

    editor.set_text(deck)
    strip.emit("slide-insert-after", 0)
    by_strip = editor.get_text()

    editor.set_text(deck)
    editor.place_cursor_at_offset(deck.index("words"))
    editor._new_slide_btn.emit("clicked")
    assert editor.get_text() == by_strip
    assert [s.title for s in editor.deck().slides] == ["One", "New slide", "Two"]
    assert "first words" in editor.deck().slides[0].body    # not cut in two


# ── I30: a pause in a long deck ───────────────────────────────────────────────

LONG = "\n\n---\n\n".join(
    f"## Slide {i}\n\nsee [this](https://example.org/{i}) and `code {i}`\n\n"
    f"^^^\n\nThe words said on slide {i}." for i in range(60))


def test_a_pause_reads_the_script_of_the_slide_that_changed(monkeypatch):
    from presence.model import parse_deck
    from presence.strip_facts import slide_facts
    read, real = [], script.script_words
    monkeypatch.setattr(script, "script_words",
                        lambda notes: read.append(notes) or real(notes))
    script.slide_timing.cache_clear()
    slide_facts(parse_deck(LONG))
    assert len(read) == 60
    read.clear()
    deck = parse_deck(LONG.replace("said on slide 30", "I say on slide 30"))
    slide_facts(deck)
    deck.timing()                                       # the word count's
    assert read == ["The words I say on slide 30."]


def test_a_row_that_says_the_same_is_not_written_again(gtk, monkeypatch):
    from presence.model import parse_deck
    from presence.sidebar import Sidebar
    from presence import slide_row
    strip = Sidebar()
    strip.update_from_deck(parse_deck(LONG))
    said, real = [], slide_row._strip_time
    monkeypatch.setattr(slide_row, "_strip_time",
                        lambda secs: said.append(secs) or real(secs))
    strip.update_from_deck(parse_deck(LONG.replace(
        "said on slide 30", "that I will say on slide 30")))
    assert len(said) == 1
    assert "9 script words" in strip._rows[30]._stats_label.get_label()


# ── #58: a filter changes no more than it says ────────────────────────────────

def filtered(path, name: str = "darken") -> Image.Image:
    uri = apply_img_effects(str(path), None, {"filter": name})
    return Image.open(BytesIO(base64.b64decode(uri.partition(",")[2])))


@pytest.mark.parametrize("mode", ["P", "L", "RGB"])
def test_what_a_png_calls_clear_stays_clear(tmp_path, mode):
    clear = (0, 0, 0) if mode == "RGB" else 0
    img = Image.new(mode, (4, 4), clear)
    if mode == "P":
        img.putpalette([0, 0, 0, 200, 100, 50])
    img.putpixel((1, 1), {"P": 1, "L": 200, "RGB": (200, 100, 50)}[mode])
    img.save(tmp_path / "logo.png", transparency=clear)
    out = filtered(tmp_path / "logo.png")
    assert out.mode == "RGBA"
    assert out.getpixel((0, 0))[3] == 0 and out.getpixel((1, 1))[3] == 255


def test_a_filter_keeps_the_photos_colour_profile(tmp_path):
    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    Image.new("RGB", (4, 4), "red").save(tmp_path / "a.jpg", icc_profile=profile)
    assert filtered(tmp_path / "a.jpg").info["icc_profile"] == profile
    # One about a printer's inks says nothing about the RGB made from them.
    inks = profile[:16] + b"CMYK" + profile[20:]
    Image.new("CMYK", (4, 4)).save(tmp_path / "b.jpg", icc_profile=inks)
    assert "icc_profile" not in filtered(tmp_path / "b.jpg").info


def test_a_16_bit_grey_picture_is_not_white(tmp_path):
    Image.new("I;16", (4, 4), 128 * 256).save(tmp_path / "scan.png")
    grey = filtered(tmp_path / "scan.png").getpixel((0, 0))
    assert all(abs(channel - round(128 * 0.62)) <= 2 for channel in grey)


# ── #59: images are not replaced unasked ──────────────────────────────────────

@pytest.fixture
def pictures(tmp_path, monkeypatch):
    """Three slides to export, beside a talk_02.png that is already there."""
    from presence import export_controller
    drawing(monkeypatch, [b"one", b"two", b"three"])
    folder = tmp_path / "out"
    folder.mkdir()
    (folder / "talk_02.png").write_bytes(b"mine")
    exports, win = controller()
    win.builds.built_pdf = tmp_path / "talk.pdf"
    win.builds.built_pdf.write_bytes(b"%PDF")
    win.documents.file_path = tmp_path / "talk.md"
    asked = []
    monkeypatch.setattr(export_controller, "ask_replace_images",
                        lambda _parent, *question: asked.append(question))
    return exports, folder, asked


def test_images_ask_before_they_replace_any(pictures):
    exports, folder, asked = pictures
    exports.write_images(folder)
    _drain_idle()
    assert [p.name for p in folder.iterdir()] == ["talk_02.png"]
    (count, name, replace, _cancel), = asked
    assert (count, name) == (1, "out")
    assert (folder / "talk_02.png").read_bytes() == b"mine"

    replace()
    _drain_idle()
    assert (folder / "talk_02.png").read_bytes() == b"two"
    assert len(list(folder.iterdir())) == 3


def test_images_with_other_names_are_no_reason_to_ask(pictures):
    exports, folder, asked = pictures
    (folder / "talk_02.png").rename(folder / "talk_04.png")
    exports.write_images(folder)
    _drain_idle()
    assert not asked and len(list(folder.iterdir())) == 4


# ── #60: the picture under the cursor ─────────────────────────────────────────

def test_the_panel_edits_the_picture_the_cursor_is_on(editor):
    line = "![a](a.png) and ![b](b.png){left}\n"
    editor.set_text(line)
    seen = []
    editor.set_image_context_callback(lambda *said: seen.append(said))
    for words in ("a.png", "b.png"):
        editor.place_cursor_at_offset(line.index(words))
        editor.check_cursor_for_image()
    assert [(attrs, alt) for attrs, alt, _place in seen] == [
        ({}, "a"), ({"position": "left"}, "b")]

    editor.set_image_attrs(seen[1][2], "right")
    assert editor.get_text() == "![a](a.png) and ![b](b.png){right}\n"
    editor.set_image_attrs(seen[0][2], "sepia")
    assert editor.get_text() == "![a](a.png){sepia} and ![b](b.png){right}\n"
