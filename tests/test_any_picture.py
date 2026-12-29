"""
test_any_picture.py — 1.30: pictures, whatever they are called.

*  A draft takes a picture whose name has a space in it (I55).
*  The panel describes a picture (I56).
*  Every reader of an address finds the same file (I57), also when it is
   written as file:// (#86).
*  Two logos of one name are two logos (#87).
*  Exported images sort in the order of the slides (#88).
"""

import re
from pathlib import Path

import pytest
from PIL import Image

from presence.model import parse_deck
from presence.slides.addresses import address_for, file_for, local_path
from presence.slides.html import deck_to_html
from presence.slides.image_attrs import format_description
from presence.slides.sources import LOCAL, UNSAFE, SourcePolicy
from presence.slides.utils import image_aspect

# What macOS puts in the name of a screenshot, among other things.
NAMES = ["my photo.png", "shot(1).png", "it's.png", "100% sure.png",
         "9.41\u202fAM.png", "a%20b c.png", "café (été).png", "plain%20.png"]


def _picture(path: Path, size=(300, 900)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, "red").save(path)
    return path


def _page(folder, address, block="", policy=None):
    page, info = deck_to_html(
        parse_deck(f"# One\n\nwords\n\n![x]({address}){block}\n"), "", None,
        base_url=str(folder), sources=policy or SourcePolicy(folder))
    return page, info[0]


# ── I55, I57: one reader, and one writer ──────────────────────────────────────

@pytest.mark.parametrize("name", NAMES)
def test_a_draft_shows_a_picture_of_any_name(tmp_path, name):
    path = _picture(tmp_path / "some where" / name)
    address = address_for(path)
    (picture,) = parse_deck(f"![x]({address})\n").slides[0].images
    assert picture.src == address, "the tag holds all of it"
    assert file_for(address) == path

    page, info = _page(None, address, "{sepia}", SourcePolicy(None))
    assert '<img src="data:image/' in page
    assert info["missing_images"] == []


def test_an_ordinary_name_is_written_as_it_is():
    assert address_for(Path("/a/50%/café.png")) == "/a/50%/café.png"


@pytest.mark.parametrize("name", NAMES)
def test_saving_a_draft_brings_such_a_picture_along(tmp_path, name):
    from presence.editor.image_files import DeckFolder
    path = _picture(tmp_path / "elsewhere" / name)
    deck = tmp_path / "talks" / "talk.md"
    deck.parent.mkdir()
    for address in (address_for(path), path.as_uri()):
        text, count = DeckFolder(deck).adopt(f"# One\n\n![x]({address})\n")
        assert count == 1
        src = parse_deck(text).slides[0].images[0].src
        assert (deck.parent / src).read_bytes() == path.read_bytes()


# ── #86: file:// ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("name", ["plain.png", "my photo.png", "100%.png"])
def test_a_file_address_is_like_any_other(tmp_path, name):
    path = _picture(tmp_path / name)
    page, info = _page(tmp_path, path.as_uri())
    plain, _ = _page(tmp_path, str(path) if " " not in name
                     else str(path).replace(" ", "%20"))
    assert page == plain                          # layout and address
    assert info["missing_images"] == []
    assert image_aspect(path.as_uri(), None) == 300 / 900
    assert '<img src="data:image/' in _page(tmp_path, path.as_uri(), "{sepia}")[0]


def test_a_file_address_is_drawn(tmp_path):
    pytest.importorskip("weasyprint")
    path = _picture(tmp_path / "my photo.png")
    deck = tmp_path / "talk.md"
    deck.write_text(f"# One\n\n---\n\nwords\n\n![x]({path.as_uri()})\n")
    from presence.slides.convert import convert
    out = tmp_path / "talk.pdf"
    convert(deck, out, None, None, None, False)
    assert b"/Subtype /Image" in out.read_bytes()


def test_one_that_is_not_there_is_named_as_it_was_written(tmp_path):
    address = (tmp_path / "no photo.png").as_uri()
    assert _page(tmp_path, address)[1]["missing_images"] == [address]


def test_a_file_address_is_no_way_out_of_the_folder(tmp_path):
    secret = _picture(tmp_path / "secret one.png")
    deck = tmp_path / "deck"
    deck.mkdir()
    page, info = _page(deck, secret.as_uri(), "{sepia}")
    assert info["outside_images"] == [secret.as_uri()]
    assert re.search(r'<img src="([^"]*)"', page)[1] == ""


@pytest.mark.parametrize("address", [
    "file:////server/x.png", "file://server/x.png", "http://[/x.png", "other:x"])
def test_an_address_of_another_kind_stops_nothing(tmp_path, address):
    """The first of these ended the build with an error."""
    assert local_path(address) is None
    for policy in (SourcePolicy(tmp_path), SourcePolicy(None)):
        assert policy.check(address) == (UNSAFE, None)
        assert _page(tmp_path, address, "{sepia}", policy)[1][
            "unloaded_images"] == [address]


def test_a_name_no_file_can_have_stops_nothing(tmp_path):
    _page(None, "file:///a%00.png", "{sepia}", SourcePolicy(None))
    assert SourcePolicy(None).check("a.png")[0] == LOCAL


# ── I56: a picture's description ──────────────────────────────────────────────

def test_a_description_cannot_end_its_own_tag():
    assert format_description(" a [red]\n barn ") == "a (red) barn"


def _editor(text: str, at: str):
    from presence.editor import Editor
    editor = Editor()
    editor.set_text(text)
    seen, edited = [], []
    editor.set_image_context_callback(lambda *said: seen.append(said),
                                      lambda *said: edited.append(said))
    editor.place_cursor_at_offset(text.index(at))
    editor.check_cursor_for_image()
    return editor, seen, edited


def test_the_panel_describes_the_picture(gtk):
    editor, seen, edited = _editor("![a](a.png) ![b|left](b.png){sepia}\n", "b.png")
    (attrs, description, place), = seen
    assert description == "b", "an old layout token is no description"
    for words in ("a", "a ", "a r", "a re", "a red"):
        assert editor.set_image_description(place, words) is (words != "a ")
        editor.check_cursor_for_image()
    assert editor.get_text() == "![a](a.png) ![a red](b.png){sepia}\n"
    editor.set_image_attrs(place, "bw")
    editor.check_cursor_for_image()
    assert len(seen) == 1 and edited == [], "its own writing is no news to it"


def test_typing_in_the_panel_is_not_undone_by_the_letter(gtk):
    editor, seen, _edited = _editor("![](a.png)\n", "a.png")
    words = "barn"
    for n in range(1, len(words) + 1):
        editor.set_image_description(seen[0][2], words[:n])
    editor.undo()
    assert editor.get_text() == "![](a.png)\n"


def test_typing_in_the_text_reaches_the_panel(gtk):
    """Or the next letter typed in the panel would take it away again."""
    editor, seen, edited = _editor("![a](a.png)\n", "](")
    editor._buffer.insert_at_cursor(" barn")
    editor.check_cursor_for_image()
    assert len(seen) == 1 and edited == [({}, "a barn")]


def test_describing_does_not_open_or_disturb_the_inspector(gtk, app_factory):
    from presence.window import MainWindow
    win = MainWindow(application=app_factory())
    try:
        text = "# One\n\n![](a.png)\n"
        win.editor.set_text(text)
        win.clock.document_replaced(text, slide=0)
        win.editor.place_cursor_at_offset(text.index("a.png"))
        win.editor.check_cursor_for_image(force=True)
        panel = win.panels._inspector.image_panel
        toggle = win.panels._toggle
        assert toggle.get_active()
        win.documents.modified = False

        panel._desc.set_text("a red ")
        assert win.editor.get_text() == text.replace("[]", "[a red]")
        assert win.documents.modified
        win.editor.check_cursor_for_image()
        assert panel._desc.get_text() == "a red ", "a space being typed stays"

        panel._pos_row.set_selected(1)
        assert "![a red](a.png){left}" in win.editor.get_text()
        panel._on_reset(None)
        assert "![a red](a.png)\n" in win.editor.get_text()

        toggle.set_active(False)
        win.editor.place_cursor_at_offset(win.editor.get_text().index("]("))
        win.editor._buffer.insert_at_cursor(" barn")
        win.editor.check_cursor_for_image()
        assert not toggle.get_active(), "typing never opens it"
        assert panel._desc.get_text() == "a red barn"
    finally:
        win.documents.modified = False
        win._close_now()


# ── #87: two logos called logo.png ────────────────────────────────────────────

def test_another_logo_of_the_same_name_is_a_change(tmp_path):
    from presence.prefs import EditorPrefs
    from presence.session import persist_logo
    prefs, told = EditorPrefs(), []
    prefs.subscribe(lambda _prefs, changed: told.append(changed))
    kept = []
    for folder, words in (("a", b"ONE"), ("b", b"TWO")):
        src = tmp_path / folder / "logo.png"
        src.parent.mkdir()
        src.write_bytes(words)
        kept.append(persist_logo(src))
        prefs.update(logo=str(kept[-1]))
    assert told == [{"logo"}, {"logo"}]
    assert [p.read_bytes() for p in kept] == [b"ONE", b"TWO"]
    assert {p.name for p in kept} == {"logo.png"}
    assert persist_logo(kept[0]) == kept[0], "its own copy, chosen again"


# ── #88: more than 99 slides ──────────────────────────────────────────────────

@pytest.mark.parametrize("count, first, last", [
    (3, "talk_01.png", "talk_03.png"), (99, "talk_01.png", "talk_99.png"),
    (100, "talk_001.png", "talk_100.png")])
def test_images_sort_as_the_slides_do(tmp_path, monkeypatch, count, first, last):
    pytest.importorskip("gi")
    from tests.test_export_controller import _drain_idle, controller, drawing
    drawing(monkeypatch, [b"%d" % n for n in range(count)])
    exports, win = controller()
    win.builds.built_pdf = tmp_path / "talk.pdf"
    win.builds.built_pdf.write_bytes(b"%PDF")
    win.documents.file_path = tmp_path / "talk.md"
    folder = tmp_path / "out"
    folder.mkdir()
    exports.write_images(folder)
    _drain_idle()
    files = sorted(folder.iterdir())
    assert (files[0].name, files[-1].name) == (first, last)
    assert [f.read_bytes() for f in files] == [b"%d" % n for n in range(count)]
