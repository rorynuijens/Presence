"""
test_safe_on_disk.py — Fixes #31 to #33, and Save as (1.12).

What must hold:

*  A bundle that cannot be opened leaves the open document, and the folder it
   lives in, as they were (#31).
*  A save that did not reach the bundle is a failed save (#32).
*  A write that fails leaves the old file whole (#33).
*  Save as asks once, brings the pictures, never replaces another deck's
   files, and leaves the document where it was if it fails.
"""

import errno
import os
import stat
import zipfile

import pytest

from presence import pres_folder
from presence.document_controller import DocumentController
from presence.session import recovery_path_for
from presence.slides import bundle, files
from presence.slides.files import write_file
from tests.test_bundle_state import _make_bundle
from tests.test_document_controller import FakeWindow, tmp_session  # noqa: F401

pytestmark = pytest.mark.usefixtures("pack_at_once")


@pytest.fixture
def full_disk(monkeypatch):
    """Every write of a new file runs out of space halfway."""
    def write(path, _write, _sync):
        path.write_bytes(b"hal")
        raise OSError(errno.ENOSPC, "No space left on device", str(path))
    monkeypatch.setattr(files, "_write_new", write)


@pytest.fixture
def open_bundle(tmp_path):
    pres = _make_bundle(tmp_path)
    win = FakeWindow()
    doc = DocumentController(win)
    doc.open_pres_file(pres, offer_theme=False)
    yield doc, win, pres
    doc.shut_down()
    doc.cleanup_pres_temp()


def deck_of(pres):
    with zipfile.ZipFile(pres) as zf:
        return zf.read("slides.md").decode()


# ── #31 A damaged bundle ──────────────────────────────────────────────────────

def not_a_zip(path):
    path.write_bytes(b"half a file")


def no_deck(path):
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("other.txt", "x")


def unreadable_deck(path):
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("slides.md", b"\x89PNG\0\0")


@pytest.mark.parametrize("damage", [not_a_zip, no_deck, unreadable_deck])
def test_a_damaged_bundle_leaves_the_open_one_alone(tmp_path, open_bundle, damage):
    doc, win, pres = open_bundle
    where = (doc.file_path, doc.pres_path, doc.pres_temp_dir, doc.output_path)
    bad = tmp_path / "bad.pres"
    damage(bad)

    doc.open_pres_file(bad)

    assert win.errors
    assert (doc.file_path, doc.pres_path, doc.pres_temp_dir, doc.output_path) == where
    win.editor.set_text("# Still here\n")
    assert doc.save()
    assert deck_of(pres) == "# Still here\n"


def test_reloading_a_half_written_bundle_keeps_the_document(open_bundle):
    doc, win, pres = open_bundle
    pres.write_bytes(b"half")

    doc.check_disk()

    assert doc.file_path.is_file()
    assert win.editor.get_text() == "# Bundled deck\n"
    assert win.errors and not win.toasts        # not "changed", for it was not read


def test_opening_another_bundle_still_removes_the_old_folder(tmp_path, open_bundle):
    doc, _win, _pres = open_bundle
    old = doc.pres_temp_dir
    (tmp_path / "two").mkdir()
    other = _make_bundle(tmp_path / "two")

    doc.open_pres_file(other, offer_theme=False)

    assert doc.pres_path == other and doc.file_path.is_file()
    assert not old.exists()


# ── #32 A bundle that was not written ─────────────────────────────────────────

def test_a_bundle_that_cannot_be_written_is_not_saved(open_bundle, monkeypatch):
    doc, win, pres = open_bundle
    monkeypatch.setattr(pres_folder.bundle, "pack",
                        lambda *_: (_ for _ in ()).throw(OSError("no room")))
    win.editor.set_text("# New words\n")
    doc.modified = True
    doc.recovery.autosave()
    done = []

    doc.save(on_done=lambda: done.append(True))

    assert doc.modified is True
    assert done == []
    assert "no room" in win.errors[0]
    assert recovery_path_for(pres).read_text() == "# New words\n"
    assert deck_of(pres) == "# Bundled deck\n"


def test_a_build_that_cannot_repack_the_bundle_does_not_raise(open_bundle, monkeypatch):
    doc, _win, _pres = open_bundle
    monkeypatch.setattr(pres_folder.bundle, "pack",
                        lambda *_: (_ for _ in ()).throw(OSError("no room")))
    doc.pack_pres()


# ── #33 Writing a file ────────────────────────────────────────────────────────

def test_a_full_disk_leaves_the_old_deck_whole(tmp_path, full_disk):
    path = tmp_path / "talk.md"
    path.write_text("# The only copy\n")
    win = FakeWindow("# New\n")
    doc = DocumentController(win)
    doc.file_path, doc.modified = path, True

    assert doc.write_document() is False

    assert path.read_text() == "# The only copy\n"
    assert doc.modified is True
    assert "talk.md" in win.errors[0]           # not the temporary name
    assert not list(tmp_path.glob(".presence-*"))


def test_a_full_disk_leaves_the_old_autosave_whole(tmp_path, full_disk):
    win = FakeWindow("# Newer\n")
    doc = DocumentController(win)
    doc.modified = True
    draft = doc.recovery.draft_path
    draft.parent.mkdir(parents=True, exist_ok=True)
    draft.write_text("# Older\n")

    doc.recovery.autosave()

    assert draft.read_text() == "# Older\n"
    assert len(win.toasts) == 1                 # said once, not every 30 s
    doc.recovery.autosave()
    assert len(win.toasts) == 1


def test_a_file_keeps_its_permissions(tmp_path):
    path = tmp_path / "a.md"
    path.write_text("old")
    path.chmod(0o640)
    write_file(path, "new")
    assert path.read_text() == "new"
    assert stat.S_IMODE(path.stat().st_mode) == 0o640


def test_a_new_file_gets_the_usual_permissions(tmp_path):
    (tmp_path / "plain").write_text("")
    write_file(tmp_path / "a.md", "new")
    assert (tmp_path / "a.md").stat().st_mode == (tmp_path / "plain").stat().st_mode


def test_a_link_stays_a_link(tmp_path):
    (tmp_path / "real.md").write_text("old")
    (tmp_path / "link.md").symlink_to("real.md")
    write_file(tmp_path / "link.md", "new")
    assert (tmp_path / "link.md").is_symlink()
    assert (tmp_path / "real.md").read_text() == "new"


def test_a_second_name_sees_the_new_text(tmp_path):
    (tmp_path / "a.md").write_text("old")
    os.link(tmp_path / "a.md", tmp_path / "b.md")
    write_file(tmp_path / "a.md", "new")
    assert (tmp_path / "b.md").read_text() == "new"


@pytest.mark.skipif(os.getuid() == 0, reason="root may write anything")
def test_a_read_only_file_is_refused_and_a_locked_folder_is_not(tmp_path):
    path = tmp_path / "a.md"
    path.write_text("old")
    path.chmod(0o444)
    with pytest.raises(PermissionError):
        write_file(path, "new")
    assert path.read_text() == "old"

    path.chmod(0o644)
    tmp_path.chmod(0o555)
    try:
        write_file(path, "new")
    finally:
        tmp_path.chmod(0o755)
    assert path.read_text() == "new"


# ── I2 Save as ────────────────────────────────────────────────────────────────

@pytest.fixture
def loose(tmp_path):
    """A deck in one folder, and an empty folder to save it to."""
    home, away = tmp_path / "home", tmp_path / "away"
    (home / "assets").mkdir(parents=True)
    away.mkdir()
    (home / "assets" / "used.png").write_bytes(b"used")
    (home / "assets" / "someone-elses.png").write_bytes(b"other")
    (home / "talk.md").write_text("# A\n\n![a](assets/used.png)\n")
    win = FakeWindow()
    doc = DocumentController(win)
    doc.load_into_editor(home / "talk.md")
    yield doc, win, away
    doc.shut_down()
    doc.cleanup_pres_temp()


def test_a_loose_deck_brings_the_pictures_it_uses(loose):
    doc, win, away = loose
    doc.save_as_markdown(away / "talk.md")
    assert [p.name for p in (away / "assets").iterdir()] == ["used.png"]
    assert win.errors == [] and win.toasts == []


def test_another_decks_picture_is_not_replaced(loose):
    doc, win, away = loose
    (away / "assets").mkdir()
    (away / "assets" / "used.png").write_bytes(b"not mine")

    doc.save_as_markdown(away / "talk.md")

    assert (away / "assets" / "used.png").read_bytes() == b"not mine"
    assert "assets/used.png" in win.toasts[0]


@pytest.mark.parametrize("name", ["taken.md", "taken.pres"])
def test_replacing_a_file_is_asked_about_by_the_chooser_only(loose, monkeypatch, name):
    doc, _win, away = loose
    (away / name).write_text("something else")
    monkeypatch.setattr(doc, "_ask_overwrite", lambda _d: pytest.fail("asked again"))
    done = []

    doc.chooser.save_to(away / name, lambda: done.append(True))

    assert done == [True]
    assert doc.display_path == away / name
    assert doc.modified is False


def test_a_name_completed_here_is_asked_about(loose, monkeypatch):
    doc, _win, away = loose
    (away / "taken.pres").write_text("something else")
    asked = []
    monkeypatch.setattr("presence.save_as.ask_replace_file",
                        lambda _w, name, go: asked.append((name, go)))

    doc.chooser.save_to(away / "taken")

    assert (away / "taken.pres").read_text() == "something else"
    assert asked[0][0] == "taken.pres"
    asked[0][1]()
    assert deck_of(away / "taken.pres").startswith("# A")


@pytest.mark.parametrize("name", ["new.md", "new.pres"])
def test_a_failed_save_as_stays_where_it_was(loose, monkeypatch, full_disk, name):
    doc, win, away = loose
    where = doc.file_path
    base = win.editor.base_path

    doc.chooser.save_to(away / name)

    assert win.errors
    assert doc.file_path == where and win.editor.base_path == base
    assert doc.pres_path is None and doc.pres_temp_dir is None


def test_saving_a_bundle_as_another_lets_the_first_folder_go(tmp_path, open_bundle):
    doc, _win, _pres = open_bundle
    old = doc.pres_temp_dir
    doc.setup_pres_save(tmp_path / "copy.pres")
    assert not old.exists() and doc.file_path.is_file()
    with zipfile.ZipFile(tmp_path / "copy.pres") as zf:
        assert "assets/pic.png" in zf.namelist()


def test_copying_into_the_bundle_is_unchanged(tmp_path):
    """A fresh folder has nothing to collide with, so nothing is reported."""
    src, dest = tmp_path / "src", tmp_path / "dest"
    (src / "assets").mkdir(parents=True)
    dest.mkdir()
    (src / "assets" / "a.png").write_bytes(b"a")
    assert bundle.copy_deck_files("![a](assets/a.png)", src, dest) == []
    assert (dest / "assets" / "a.png").read_bytes() == b"a"
