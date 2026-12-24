"""
test_bundle_state.py — A window lets go of a bundle when it opens a plain file.

Opening a ``.pres`` unpacks it into a working folder and remembers where it
came from, so a build can re-pack the new PDF into it.  Opening a Markdown
file afterwards in the same window has to forget the bundle.  When it did
not, the next build packed the Markdown file's folder (say, ~/Downloads)
into the old bundle's ``.pres~``.  That folder held the ``.pres~`` itself,
so the zip read itself as it grew, the window hung and the disk filled.

These drive the real DocumentController, packing included, against the
stand-in window of test_document_controller.py.
"""

import zipfile
from pathlib import Path

import pytest

from presence.document_controller import DocumentController
from presence.slides import bundle
from tests.test_document_controller import FakeWindow, tmp_session  # noqa: F401

pytestmark = pytest.mark.usefixtures("pack_at_once")


def _make_bundle(folder: Path) -> Path:
    """A small .pres in *folder*, with a deck and one picture."""
    src = folder / "src"
    (src / "assets").mkdir(parents=True)
    (src / "slides.md").write_text("# Bundled deck\n")
    (src / "assets" / "pic.png").write_bytes(b"png")
    pres = folder / "talk.pres"
    bundle.pack(pres, src, src / "slides.md")
    return pres


def _open_bundle_then_markdown(tmp_path):
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    pres = _make_bundle(downloads)
    (downloads / "holiday.mp4").write_bytes(b"x" * 4096)   # someone else's file
    md = downloads / "notes.md"
    md.write_text("# A loose deck\n")

    win = FakeWindow()
    doc = DocumentController(win)
    doc.open_pres_file(pres, offer_theme=False)
    working = doc.pres_temp_dir
    assert doc.pres_path == pres and working.is_dir()

    doc.load_into_editor(md)
    return doc, win, pres, md, working


def test_opening_markdown_after_a_bundle_lets_the_bundle_go(tmp_path):
    doc, win, pres, md, working = _open_bundle_then_markdown(tmp_path)

    assert doc.pres_path is None
    assert doc.pres_temp_dir is None
    assert not working.exists()             # the unpacked copy is removed
    assert doc.file_path == md
    assert win.title == "notes.md"          # not the bundle's name


def test_a_build_after_that_leaves_the_bundle_alone(tmp_path):
    doc, _win, pres, _md, _working = _open_bundle_then_markdown(tmp_path)
    before = pres.read_bytes()

    doc.pack_pres()                         # what a finished build calls

    assert pres.read_bytes() == before
    assert not pres.with_suffix(".pres~").exists()


def test_the_bundle_is_never_packed_from_another_folder(tmp_path):
    """Even if the state is wrong again, the wrong folder is not packed."""
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    pres = _make_bundle(downloads)
    before = pres.read_bytes()
    md = downloads / "notes.md"
    md.write_text("# A loose deck\n")

    doc = DocumentController(FakeWindow())
    doc.open_pres_file(pres, offer_theme=False)
    doc.file_path = md                      # the state 1.8.1 left behind

    with pytest.raises(OSError):            # and a save says that it failed
        doc.pack_pres(overwrite=True)

    assert pres.read_bytes() == before
    assert not pres.with_suffix(".pres~").exists()


def test_a_bundle_still_repacks_from_its_own_folder(tmp_path):
    pres = _make_bundle(tmp_path)
    doc = DocumentController(FakeWindow())
    doc.open_pres_file(pres, offer_theme=False)
    (doc.pres_temp_dir / "slides.pdf").write_bytes(b"%PDF-new")

    doc.pack_pres()

    with zipfile.ZipFile(pres) as zf:
        assert zf.read("slides.pdf") == b"%PDF-new"
        assert zf.read("assets/pic.png") == b"png"


def test_markdown_inside_the_bundle_keeps_it(tmp_path):
    """open_pres_file() loads the bundle's own slides.md the same way."""
    pres = _make_bundle(tmp_path)
    doc = DocumentController(FakeWindow())
    doc.open_pres_file(pres, offer_theme=False)

    assert doc.pres_path == pres
    assert doc.file_path == doc.pres_temp_dir / "slides.md"


def test_pack_never_copies_the_zip_into_itself(tmp_path):
    folder = tmp_path / "deck"
    folder.mkdir()
    (folder / "slides.md").write_text("# Deck\n")
    (folder / "other.txt").write_text("hello")
    zip_path = folder / "talk.pres~"

    bundle.pack(zip_path, folder, folder / "slides.md")

    with zipfile.ZipFile(zip_path) as zf:
        assert sorted(zf.namelist()) == ["other.txt", "slides.md"]
