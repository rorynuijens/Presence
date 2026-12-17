"""
test_image_insert.py — Inserting a picture writes a path a slide can use.

A slide's image source ends at whitespace or a closing paren
(`splitter._IMAGE_RE`), so a picture called "My Holiday Photo.png" produces a
tag that parses as no image at all, and "shot(1).png" produces one truncated
to "shot(1".  Either way the writer chose a file and got nothing on the slide.

Presence copies the picture into `assets/` next to the document, so it owns
that copy's name and can give it one the document is able to refer to.  These
tests are about that naming, and about what happens when there is nowhere to
copy to.

The naming logic is a static method and the copy step only touches the
filesystem, so neither needs a widget — which is just as well, since GTK 4
widgets segfault under this suite's conftest.
"""

import os

import pytest

from pathlib import Path

from presence.editor import Editor, _same_file
from presence.slides.splitter import _IMAGE_RE


def parsed_src(tag: str):
    """What the splitter would actually read out of *tag*, or None."""
    match = _IMAGE_RE.search(tag)
    return match.group(2) if match else None


# ── Naming the copy ───────────────────────────────────────────────────────────

def test_a_plain_name_is_left_alone():
    assert Editor._asset_name(Path("/pictures/barn.jpg")) == "barn.jpg"


def test_spaces_become_hyphens():
    assert Editor._asset_name(Path("/p/My Holiday Photo.png")) == "My-Holiday-Photo.png"


def test_brackets_and_quotes_go():
    assert Editor._asset_name(Path("/p/shot(1).png")) == "shot-1.png"
    assert Editor._asset_name(Path("/p/it's here.png")) == "it-s-here.png"


def test_a_run_of_unsafe_characters_collapses_to_one_hyphen():
    assert Editor._asset_name(Path("/p/a   b.png")) == "a-b.png"


def test_leading_and_trailing_hyphens_are_trimmed():
    assert Editor._asset_name(Path("/p/ spaced .png")) == "spaced.png"


def test_a_name_of_nothing_but_spaces_still_gets_a_name():
    assert Editor._asset_name(Path("/p/   .png")) == "image.png"


def test_non_ascii_names_are_kept():
    """The syntax can carry them, so there is no reason to mangle them."""
    assert Editor._asset_name(Path("/p/café.png")) == "café.png"


@pytest.mark.parametrize("name", [
    "My Holiday Photo.png", "shot(1).png", "it's here.png", " spaced .png",
])
def test_every_renamed_copy_can_be_read_back_out_of_a_slide(name):
    """The point of the renaming: the tag has to parse to the file it names."""
    safe = Editor._asset_name(Path("/pictures") / name)

    assert parsed_src(f"![alt](assets/{safe})") == f"assets/{safe}"


def test_the_original_names_are_what_break():
    """Pins the bug itself, so a future change cannot quietly reintroduce it."""
    assert parsed_src("![alt](assets/My Holiday Photo.png)") is None
    assert parsed_src("![alt](assets/shot(1).png)") == "assets/shot(1"


# ── Copying next to the document ──────────────────────────────────────────────

class FakeEditor:
    """Editor's copy step, without a widget."""

    _UNSAFE_IN_SRC = Editor._UNSAFE_IN_SRC
    _PORTAL_DIR_RE = Editor._PORTAL_DIR_RE
    _asset_name = staticmethod(Editor._asset_name)
    _copy_into_assets = Editor._copy_into_assets
    _is_portal_path = classmethod(Editor.__dict__["_is_portal_path"].__func__)
    _why_copy_failed = Editor._why_copy_failed
    _cannot_write_beside_document = Editor._cannot_write_beside_document

    def __init__(self, base_path=None):
        self._base_path = base_path


def test_a_picture_is_copied_next_to_the_document(tmp_path):
    doc = tmp_path / "talk.md"
    doc.write_text("")
    src = tmp_path / "pictures" / "My Holiday Photo.png"
    src.parent.mkdir()
    src.write_bytes(b"PNGDATA")

    rel = FakeEditor(doc)._copy_into_assets(src)

    assert rel == "assets/My-Holiday-Photo.png"
    assert (tmp_path / "assets" / "My-Holiday-Photo.png").read_bytes() == b"PNGDATA"


def test_the_same_picture_twice_is_copied_once(tmp_path):
    doc = tmp_path / "talk.md"
    doc.write_text("")
    src = tmp_path / "barn.png"
    src.write_bytes(b"PNGDATA")
    editor = FakeEditor(doc)

    first = editor._copy_into_assets(src)
    second = editor._copy_into_assets(src)

    assert first == second == "assets/barn.png"
    assert len(list((tmp_path / "assets").iterdir())) == 1


def test_a_different_picture_of_the_same_name_does_not_overwrite(tmp_path):
    """
    Two folders each holding a "shot.png" must stay two pictures.

    Reusing the name would silently change what the first tag in the document
    points at, which is the kind of thing a writer finds out on stage.
    """
    doc = tmp_path / "talk.md"
    doc.write_text("")
    one = tmp_path / "a" / "shot.png"
    two = tmp_path / "b" / "shot.png"
    for path, data in ((one, b"FIRST"), (two, b"SECOND")):
        path.parent.mkdir()
        path.write_bytes(data)
    editor = FakeEditor(doc)

    first = editor._copy_into_assets(one)
    second = editor._copy_into_assets(two)

    assert first == "assets/shot.png"
    assert second == "assets/shot-2.png"
    assert (tmp_path / "assets" / "shot.png").read_bytes() == b"FIRST"
    assert (tmp_path / "assets" / "shot-2.png").read_bytes() == b"SECOND"


def test_no_document_means_nowhere_to_copy_to(tmp_path):
    src = tmp_path / "barn.png"
    src.write_bytes(b"PNGDATA")

    assert FakeEditor(None)._copy_into_assets(src) is None


def test_a_copy_that_cannot_be_made_reports_rather_than_raises(tmp_path):
    doc = tmp_path / "nowhere" / "talk.md"          # its folder does not exist
    src = tmp_path / "barn.png"
    src.write_bytes(b"PNGDATA")

    assert FakeEditor(doc)._copy_into_assets(src) is None


# ── Telling one file from another ─────────────────────────────────────────────

def test_same_file_sees_through_two_paths_to_one_file(tmp_path):
    a = tmp_path / "one.png"
    a.write_bytes(b"DATA")

    assert _same_file(a, a) is True


def test_same_file_compares_contents_not_names(tmp_path):
    a = tmp_path / "a.png"
    b = tmp_path / "b.png"
    a.write_bytes(b"DATA")
    b.write_bytes(b"DATA")

    assert _same_file(a, b) is True


def test_same_file_is_false_for_different_pictures(tmp_path):
    a = tmp_path / "a.png"
    b = tmp_path / "b.png"
    a.write_bytes(b"FIRST")
    b.write_bytes(b"SECOND!")

    assert _same_file(a, b) is False


def test_same_file_compares_bytes_not_just_size(tmp_path):
    """Two different pictures can easily be the same number of bytes."""
    a = tmp_path / "a.png"
    b = tmp_path / "b.png"
    a.write_bytes(b"AAAAAAAA")
    b.write_bytes(b"BBBBBBBB")

    assert _same_file(a, b) is False


def test_same_file_is_false_when_one_is_missing(tmp_path):
    a = tmp_path / "a.png"
    a.write_bytes(b"DATA")

    assert _same_file(a, tmp_path / "gone.png") is False


# ── Nothing to copy to ────────────────────────────────────────────────────────

def test_an_unsaved_presentation_says_why_it_cannot_take_the_picture(tmp_path):
    """
    With no document on disk there is no assets/ to copy into, and the path as
    it stands would produce a tag that renders nothing.  Say so rather than
    inserting one.
    """
    src = tmp_path / "My Holiday Photo.png"
    src.write_bytes(b"PNGDATA")

    inserted, notices = _insert_without_a_widget(None, src)

    assert inserted == []
    assert notices and "Save the presentation first" in notices[0]


def test_an_unsaved_presentation_still_takes_a_plain_name(tmp_path):
    """A path the syntax can carry works fine without a document to sit beside."""
    src = tmp_path / "barn.png"
    src.write_bytes(b"PNGDATA")

    inserted, notices = _insert_without_a_widget(None, src)

    assert inserted == [f"![barn]({src})"]
    assert notices == []


def _insert_without_a_widget(base_path, src: Path):
    """
    Run Editor._on_layout_insert's logic with the widget parts stubbed.

    The method's decision — copy, refuse, or insert as-is — is what matters
    here; _replace_selection and grab_focus are the widget's business.
    """
    inserted, notices = [], []

    class Stub(FakeEditor):
        _on_layout_insert = Editor._on_layout_insert

        def _replace_selection(self, text):
            inserted.append(text)

        def emit(self, _signal, message):
            notices.append(message)

        @property
        def _view(self):
            class _V:
                grab_focus = staticmethod(lambda: None)
            return _V()

    Stub(base_path)._on_layout_insert(src.stem, str(src))
    return inserted, notices


# ── Writing a picture's settings back into the document ──────────────────────
#
# The panel writes on every slider step, so this is a ranged edit rather than
# a whole-buffer replace: replacing the buffer would throw away the cursor and
# the scroll position on every move. A real Gtk.TextBuffer is not a widget, so
# these need no display — the same trick test_editor_selection.py uses.

import pytest

gi = pytest.importorskip("gi")
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402


class BufferOnly:
    """Editor's image write-back, without a widget."""

    _image_on_line   = Editor._image_on_line
    set_image_attrs  = Editor.set_image_attrs
    check_cursor_for_image = Editor.check_cursor_for_image

    def __init__(self, text: str = "") -> None:
        self._buffer = Gtk.TextBuffer()
        self._buffer.set_text(text)
        # Connected so the real method's block/unblock has something to act on.
        self._buffer.connect("changed", self._on_buffer_changed)
        self._image_context_cb = None
        self._last_img_line = -1
        self.emitted: list = []

    def _on_buffer_changed(self, *_a) -> None:
        pass

    def get_text(self) -> str:
        return self._buffer.get_text(self._buffer.get_start_iter(),
                                     self._buffer.get_end_iter(), True)

    def emit(self, signal, text) -> None:
        self.emitted.append((signal, text))

    def put_cursor_on_line(self, line_no: int) -> None:
        ok, it = self._buffer.get_iter_at_line(line_no)
        assert ok
        self._buffer.place_cursor(it)


def test_a_block_is_written_onto_a_bare_tag():
    ed = BufferOnly("## Heading\n\n![a red barn](barn.jpg)\n")
    ed.set_image_attrs(2, "left sepia")
    assert "![a red barn](barn.jpg){left sepia}" in ed.get_text()


def test_an_existing_block_is_replaced_not_appended():
    ed = BufferOnly("![a](a.png){left sepia}\n")
    ed.set_image_attrs(0, "background darken")
    assert ed.get_text().startswith("![a](a.png){background darken}")
    assert "sepia" not in ed.get_text()


def test_an_empty_block_hands_the_picture_back():
    ed = BufferOnly("![a](a.png){left sepia}\n")
    ed.set_image_attrs(0, "")
    assert ed.get_text().startswith("![a](a.png)\n")
    assert "{" not in ed.get_text()


def test_only_the_tag_is_touched():
    """Text either side of the picture must survive the replacement."""
    ed = BufferOnly("before ![a](a.png){left} after\n")
    ed.set_image_attrs(0, "right")
    assert ed.get_text().startswith("before ![a](a.png){right} after")


def test_writing_the_same_block_changes_nothing():
    """The panel re-emits freely; an unchanged write must not stack undo
    steps or start a build."""
    ed = BufferOnly("![a](a.png){left}\n")
    ed.set_image_attrs(0, "left")
    assert ed.emitted == []


def test_a_write_announces_itself():
    """set_text blocks the buffer's own handler, so the change is emitted by
    hand — SettleClock owns what happens next."""
    ed = BufferOnly("![a](a.png)\n")
    ed.set_image_attrs(0, "left")
    assert [s for s, _ in ed.emitted] == ["changed"]


def test_a_line_with_no_picture_is_left_alone():
    ed = BufferOnly("just some prose\n")
    ed.set_image_attrs(0, "left")
    assert ed.get_text() == "just some prose\n"
    assert ed.emitted == []


def test_the_cursor_landing_on_a_picture_reports_what_it_pins():
    seen = []
    ed = BufferOnly("## Heading\n\n![a red barn](barn.jpg){left sepia}\n")
    ed._image_context_cb = lambda attrs, desc, line: seen.append((attrs, desc, line))
    ed.put_cursor_on_line(2)
    ed.check_cursor_for_image()
    assert seen == [({"position": "left", "filter": "sepia"}, "a red barn", 2)]


def test_moving_off_a_picture_is_reported_once():
    seen = []
    ed = BufferOnly("![a](a.png)\n\nprose\n")
    ed._image_context_cb = lambda attrs, desc, line: seen.append(attrs)
    ed.put_cursor_on_line(0)
    ed.check_cursor_for_image()
    ed.put_cursor_on_line(2)
    ed.check_cursor_for_image()
    ed.check_cursor_for_image()          # still off it; must not repeat
    assert seen == [{}, None]


def test_staying_on_one_picture_does_not_re_report_it():
    seen = []
    ed = BufferOnly("![a](a.png){left}\n")
    ed._image_context_cb = lambda attrs, desc, line: seen.append(attrs)
    ed.put_cursor_on_line(0)
    ed.check_cursor_for_image()
    ed.check_cursor_for_image()
    assert len(seen) == 1


def test_a_click_re_reports_the_picture_already_showing():
    """Clicking the picture you are on must still open its settings."""
    seen = []
    ed = BufferOnly("![a](a.png){left}\n")
    ed._image_context_cb = lambda attrs, desc, line: seen.append(attrs)
    ed.put_cursor_on_line(0)
    ed.check_cursor_for_image()
    ed.check_cursor_for_image(force=True)
    assert len(seen) == 2


# ── Saying which half of the copy was impossible ─────────────────────────────
#
# The picture and the document are two different folders, and a failure in
# either produced the same sentence — the one naming the picture's. Under
# Flatpak the document's is the usual culprit: a deck opened from a folder the
# sandbox cannot write comes back as a /run/flatpak/doc/ handout holding that
# one file, where mkdir("assets") is EPERM. Every picture then fails, and the
# writer is sent to inspect the folder that was fine.

# Root writes through a read-only mode, so there the folder cannot be made
# unwritable at all — which is the usual case in a CI container or a cloud
# session, not a reason the code is wrong.
@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0,
                    reason="root can write to a read-only folder")
def test_a_read_only_document_folder_is_named_as_the_problem(tmp_path):
    doc_dir = tmp_path / "readonly"
    doc_dir.mkdir()
    doc = doc_dir / "talk.md"
    doc.write_text("# Talk")
    src = tmp_path / "photo.png"
    src.write_bytes(b"PNGDATA")
    doc_dir.chmod(0o500)                     # readable, not writable
    try:
        ed = FakeEditor(doc)
        assert ed._copy_into_assets(src) is None
        assert ed._why_copy_failed(src) == "document"
    finally:
        doc_dir.chmod(0o700)


def test_an_unreadable_picture_is_still_blamed_on_the_picture(tmp_path):
    doc = tmp_path / "talk.md"
    doc.write_text("# Talk")
    ed = FakeEditor(doc)
    assert ed._why_copy_failed(tmp_path / "not-there.png") == "source"


def test_a_portal_document_folder_is_recognised_without_touching_disk():
    """It cannot be probed by writing to it — the answer has to be by sight."""
    assert Editor._is_portal_path(Path("/run/flatpak/doc/_LhB_5jx/talk.md"))
    assert Editor._is_portal_path(Path("/run/user/1000/doc/qgg0JHJ/talk.md"))
    assert not Editor._is_portal_path(Path("/var/home/me/Documents/talk.md"))
    assert not Editor._is_portal_path(Path("/run/media/usb/talk.md"))


def test_the_message_names_the_document_not_the_picture(tmp_path):
    doc = tmp_path / "presentation_TEN.md"
    doc.write_text("# Talk")
    message = FakeEditor(doc)._cannot_write_beside_document()
    assert "presentation_TEN.md" in message
    assert "assets" in message
    # The remedy is to move the deck, not to go looking at the picture.
    assert "Documents" in message


def test_a_temporary_picture_path_is_never_written_into_the_document(tmp_path):
    """
    A document-portal path belongs to this run of the app. Writing one into a
    slide gives a tag that works until the window closes and is broken by the
    time the deck is opened again — worse than refusing, because it fails
    later and somewhere else.
    """
    inserted, notices = [], []

    class Stub(FakeEditor):
        _on_layout_insert = Editor._on_layout_insert

        def _replace_selection(self, text):
            inserted.append(text)

        def emit(self, _signal, message):
            notices.append(message)

        @property
        def _view(self):
            class _V:
                grab_focus = staticmethod(lambda: None)
            return _V()

    doc = tmp_path / "talk.md"
    doc.write_text("# Talk")
    # A portal path that exists: the file is real, its folder is the handout.
    portal = tmp_path / "photo.png"
    portal.write_bytes(b"PNGDATA")

    stub = Stub(doc)
    # Force the copy to fail the way an unwritable document folder does.
    stub._copy_into_assets = lambda _src: None
    stub._why_copy_failed = lambda _src: "document"
    stub._on_layout_insert("photo", str(portal))

    assert inserted == [], "a failed copy must not insert a tag anyway"
    assert notices and "assets" in notices[0]
