"""
test_paste_picture.py — Ctrl+V with a picture on the clipboard.

Screenshots are the most common kind of slide picture, and they live on the
clipboard, not in a file.  A pasted picture is saved into assets/ by the same
copy drag and drop uses, and the tag goes in at the cursor with its
description empty and the cursor inside it.  An unsaved draft has no folder
yet, so the picture waits in Presence's data folder until the first save
copies it in.

Nothing here touches the real clipboard: the paste is driven through
``Pictures.paste()``, and the "is this a picture?" decision through a stand-in
clipboard that offers chosen formats.
"""

import pytest

PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
       b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\x0f"
       b"\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82")


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    import presence.session as s
    d = tmp_path / "data"
    monkeypatch.setattr(s, "_data_dir", lambda: d)
    return d


def cursor_offset(editor) -> int:
    buf = editor._buffer
    return buf.get_iter_at_mark(buf.get_insert()).get_offset()


def test_a_saved_deck_gets_the_picture_in_assets(gtk, tmp_path, data_dir):
    from presence.editor import Editor
    deck = tmp_path / "deck"
    deck.mkdir()
    editor = Editor()
    editor.set_text("# Slide\n\n")
    editor.set_base_path(deck / "talk.md")
    editor._buffer.place_cursor(editor._buffer.get_end_iter())

    rel = editor.pictures.paste(PNG)

    assert rel.startswith("assets/pasted-") and rel.endswith(".png")
    assert (deck / rel).read_bytes() == PNG
    assert editor.get_text() == f"# Slide\n\n![]({rel})"
    # The cursor waits inside the empty description.
    assert cursor_offset(editor) == len("# Slide\n\n![")
    # Nothing is left behind in the holding folder.
    assert not list((data_dir / "pasted").glob("*"))


def test_two_pastes_in_the_same_second_do_not_collide(gtk, tmp_path, data_dir):
    from presence.editor import Editor
    deck = tmp_path / "deck"
    deck.mkdir()
    editor = Editor()
    editor.set_base_path(deck / "talk.md")
    first = editor.pictures.paste(PNG)
    second = editor.pictures.paste(PNG[:-1] + b"\x83")   # a different picture
    assert first != second
    assert len(list((deck / "assets").iterdir())) == 2


def test_a_draft_holds_the_picture_until_its_first_save(gtk, tmp_path, data_dir):
    from presence.editor import Editor
    editor = Editor()
    rel = editor.pictures.paste(PNG)
    held = data_dir / "pasted"
    assert rel.startswith(str(held))
    assert editor.get_text() == f"![]({rel})"

    deck = tmp_path / "deck"
    deck.mkdir()
    editor.set_base_path(deck / "talk.md")
    assert editor.adopt_outside_pictures() == 1
    assert "](assets/pasted-" in editor.get_text()


def test_the_sweep_clears_old_pasted_pictures(data_dir):
    import os
    import time
    from presence.session import pasted_dir, prune_recovery_files
    pasted_dir().mkdir(parents=True)
    old = pasted_dir() / "pasted-old.png"
    new = pasted_dir() / "pasted-new.png"
    old.write_bytes(PNG)
    new.write_bytes(PNG)
    month_ago = time.time() - 40 * 86400
    os.utime(old, (month_ago, month_ago))
    removed = prune_recovery_files()
    assert old in removed
    assert not old.exists() and new.exists()


def test_a_picture_a_draft_still_shows_is_kept(data_dir):
    """#96: the draft was offered again, without its picture."""
    import os
    import time
    from presence.session import (pasted_dir, prune_recovery_files,
                                  recovery_dir)
    pasted_dir().mkdir(parents=True)
    recovery_dir().mkdir(parents=True, exist_ok=True)
    shown, gone = pasted_dir() / "pasted 1.png", pasted_dir() / "pasted-2.png"
    abandoned = recovery_dir() / "untitled-old.md"
    abandoned.write_text(f"![]({gone})\n")
    (recovery_dir() / "untitled-new.md").write_text(
        f"![]({str(shown).replace(' ', '%20')})\n")
    month_ago = time.time() - 40 * 86400
    for file in (shown, gone):
        file.write_bytes(PNG)
    for file in (shown, gone, abandoned):
        os.utime(file, (month_ago, month_ago))
    assert set(prune_recovery_files()) == {gone, abandoned}
    assert shown.exists()


class FakeClipboard:
    def __init__(self, formats):
        self._formats = formats

    def get_formats(self):
        return self._formats


def formats(*gtypes):
    from gi.repository import Gdk
    b = Gdk.ContentFormatsBuilder.new()
    for g in gtypes:
        b.add_gtype(g)
    return b.to_formats()


def test_a_picture_alone_pastes_as_a_picture(gtk):
    from gi.repository import Gdk
    from presence.editor.pictures import Pictures
    assert Pictures._clipboard_has_picture(FakeClipboard(formats(Gdk.Texture)))


def test_text_wins_when_the_clipboard_offers_both(gtk):
    from gi.repository import Gdk, GObject
    from presence.editor.pictures import Pictures
    both = FakeClipboard(formats(Gdk.Texture, GObject.TYPE_STRING))
    assert not Pictures._clipboard_has_picture(both)


def test_text_alone_pastes_as_text(gtk):
    from gi.repository import GObject
    from presence.editor.pictures import Pictures
    assert not Pictures._clipboard_has_picture(
        FakeClipboard(formats(GObject.TYPE_STRING)))
