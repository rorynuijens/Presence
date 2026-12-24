"""
test_bundles.py — 1.14: bundles, recovery, and one way to write a file.

*  Packing happens on a thread, and whatever the writer does meanwhile, no
   word and no file is lost (I7).
*  An autosave is quiet, and goes when its words are saved or discarded (I8).
*  Every file Presence keeps is written by slides/files.py (I9).
*  No zip raises, no file date stops one from being made, and the theme
   editor's preview loads nothing (#37 to #39).
"""
import ast
import errno
import os
import threading
import time
import zipfile
from pathlib import Path

import pytest

from presence.slides import bundle, theme_install
from presence.slides.archive import ArchiveRefused, open_zip, safe_extract, write_zip

pytest.importorskip("gi")
from presence import pres_folder                                 # noqa: E402
from presence.document_controller import DocumentController      # noqa: E402
from presence.session import recovery_path_for                   # noqa: E402
from tests.test_bundle_state import _make_bundle                 # noqa: E402
from tests.test_document_controller import FakeWindow, tmp_session  # noqa: E402, F401
from tests.test_recovery import dialogs                          # noqa: E402, F401


def deck_of(pres):
    with zipfile.ZipFile(pres) as zf:
        assert zf.testzip() is None
        return zf.read("slides.md").decode()


@pytest.fixture
def opened(tmp_path):
    pres = _make_bundle(tmp_path)
    win = FakeWindow()
    doc = DocumentController(win)
    doc.open_pres_file(pres, offer_theme=False)
    yield doc, win, pres
    doc.shut_down()
    doc.discard_pres_temp()


@pytest.fixture
def gate(monkeypatch):
    """Packing waits until the gate is set, as a big bundle would."""
    go = threading.Event()
    real = bundle.pack

    def slow(*args):
        assert go.wait(10)
        real(*args)
    monkeypatch.setattr(bundle, "pack", slow)
    yield go
    go.set()


def type_(doc, win, text):
    win.editor.set_text(text)
    doc.modified = True


# ── I7: while a bundle is being packed ────────────────────────────────────────

def test_a_save_returns_before_the_bundle_is_packed(opened, gate):
    doc, win, pres = opened
    type_(doc, win, "# New\n")
    done = []
    assert doc.save(on_done=lambda: done.append(True))
    assert doc.modified and done == [] and deck_of(pres) == "# Bundled deck\n"
    gate.set()
    doc.packer.finish()
    assert not doc.modified and done == [True] and deck_of(pres) == "# New\n"
    assert not doc.disk.changed()


def test_words_typed_during_a_save_are_still_unsaved(opened, gate):
    doc, win, pres = opened
    type_(doc, win, "# New\n")
    doc.save()
    type_(doc, win, "# Newer\n")
    doc.recovery.autosave()
    gate.set()
    doc.packer.finish()
    assert doc.modified and win.title.endswith("•")
    assert recovery_path_for(pres).read_text() == "# Newer\n"
    assert deck_of(pres) == "# New\n"


def test_closing_during_a_save_waits_for_it(opened, gate, dialogs):  # noqa: F811
    doc, win, pres = opened
    type_(doc, win, "# New\n")
    doc.save()
    closed = []
    doc.check_unsaved(lambda: closed.append(deck_of(pres)))
    assert closed == [] and dialogs == []
    gate.set()
    doc.packer.finish()
    assert closed == ["# New\n"]


def test_a_save_that_fails_closes_nothing(opened, monkeypatch, dialogs):  # noqa: F811
    doc, win, pres = opened
    monkeypatch.setattr(bundle, "pack",
                        lambda *_a: (_ for _ in ()).throw(OSError("no room")))
    type_(doc, win, "# New\n")
    doc.save()
    closed = []
    doc.check_unsaved(lambda: closed.append(True))
    doc.packer.finish()
    assert closed == [] and doc.modified and "no room" in win.errors[0]
    doc.check_unsaved(lambda: closed.append(True))
    assert len(dialogs) == 1                    # and the next close asks


def test_words_typed_after_save_and_close_are_asked_about(opened, gate, dialogs):  # noqa: F811
    doc, win, _pres = opened
    type_(doc, win, "# New\n")
    closed = []
    doc.check_unsaved(lambda: closed.append(True))
    dialogs[0].answer("save")
    type_(doc, win, "# Newer\n")
    gate.set()
    doc.packer.finish()
    assert closed == [] and len(dialogs) == 2


@pytest.mark.parametrize("leave", ["open", "close"])
def test_leaving_during_a_build_repack_leaves_no_file_out(opened, gate, tmp_path, leave):
    doc, _win, pres = opened
    (doc.pres_temp_dir / "slides.pdf").write_bytes(b"%PDF")
    doc.pack_pres()
    working = doc.pres_temp_dir
    threading.Timer(0.1, gate.set).start()
    if leave == "open":
        other = tmp_path / "other.md"
        other.write_text("# Other\n")
        doc.load_into_editor(other)
    else:
        doc.shut_down()
        doc.discard_pres_temp()
    assert not working.exists()
    with zipfile.ZipFile(pres) as zf:
        assert set(zf.namelist()) == {"slides.md", "assets/pic.png", "slides.pdf"}


def test_two_saves_end_with_the_last_one(opened, gate):
    doc, win, pres = opened
    for text in ("# One\n", "# Two\n"):
        type_(doc, win, text)
        doc.save()
    gate.set()
    doc.packer.finish()
    assert deck_of(pres) == "# Two\n" and not doc.modified and doc.saving is None


def test_a_picture_added_while_saving_as_comes_along(opened, gate, tmp_path):
    doc, win, pres = opened
    new = tmp_path / "copy.pres"
    doc.setup_pres_save(new)
    assert doc.pres_path == pres                # not there yet
    (doc.pres_temp_dir / "assets" / "late.png").write_bytes(b"late")
    type_(doc, win, "![](assets/late.png)\n")
    gate.set()
    doc.packer.finish()
    assert doc.pres_path == new and doc.modified
    doc.save()
    doc.packer.finish()
    with zipfile.ZipFile(new) as zf:
        assert zf.read("assets/late.png") == b"late"


def test_a_bundle_that_has_not_changed_is_not_written(opened):
    doc, win, pres = opened
    win.editor.set_text("# Bundled deck\n")
    before = pres.stat().st_ino, pres.stat().st_mtime_ns

    def after():
        doc.packer.finish()
        return pres.stat().st_ino, pres.stat().st_mtime_ns
    doc.pack_pres()
    doc.save()
    assert after() == before

    (doc.pres_temp_dir / "assets" / "new.png").write_bytes(b"new")
    doc.pack_pres()
    assert after() != before

    pres.unlink()
    doc.save()
    after()
    assert deck_of(pres) == "# Bundled deck\n"


def test_the_main_loop_delivers_the_answer(opened):
    from gi.repository import GLib
    doc, win, _pres = opened
    type_(doc, win, "# New\n")
    done = []
    doc.save(on_done=lambda: done.append(True))
    until = time.monotonic() + 5
    while not done and time.monotonic() < until:
        GLib.MainContext.default().iteration(False)
        time.sleep(0.002)
    assert done == [True] and not doc.packer.busy


def test_pictures_are_stored_and_words_are_packed(tmp_path):
    (tmp_path / "a.JPG").write_bytes(b"x" * 1000)
    (tmp_path / "a.svg").write_bytes(b"x" * 1000)
    write_zip(tmp_path / "z.zip", [(tmp_path / n, n) for n in ("a.JPG", "a.svg")])
    with zipfile.ZipFile(tmp_path / "z.zip") as zf:
        assert [i.compress_type for i in zf.infolist()] == [
            zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED]


# ── I8: autosaves ─────────────────────────────────────────────────────────────

@pytest.fixture
def loose(tmp_path):
    path = tmp_path / "talk.md"
    path.write_text("# Saved\n")
    win = FakeWindow()
    doc = DocumentController(win)
    doc.load_into_editor(path)
    yield doc, win, path
    doc.shut_down()


def test_an_autosave_is_quiet_and_only_for_new_words(loose):
    doc, win, path = loose
    type_(doc, win, "# Typed\n")
    doc.recovery.autosave()
    kept = recovery_path_for(path)
    first = kept.stat().st_ino
    doc.recovery.autosave()
    assert kept.stat().st_ino == first and win.toasts == []
    type_(doc, win, "# Typed more\n")
    doc.recovery.autosave()
    assert kept.read_text() == "# Typed more\n"
    kept.unlink()
    doc.recovery.autosave()
    assert kept.exists()


@pytest.mark.parametrize("leave", ["close", "open"])
def test_discarded_words_are_not_offered_again(loose, tmp_path, leave):
    doc, win, path = loose
    type_(doc, win, "# Typed\n")
    doc.recovery.autosave()
    if leave == "close":
        doc.shut_down()
    else:
        other = tmp_path / "other.md"
        other.write_text("# Other\n")
        doc.load_into_editor(other)
    assert not recovery_path_for(path).exists()


def test_closing_an_unedited_document_keeps_its_autosave(loose):
    """It was offered, and the question was closed without an answer."""
    doc, _win, path = loose
    kept = recovery_path_for(path)
    kept.parent.mkdir(parents=True, exist_ok=True)
    kept.write_text("# Lost words\n")
    doc.shut_down()
    assert kept.exists()


@pytest.mark.parametrize("answer, stays", [("keep", False), ("later", True)])
def test_keeping_the_saved_version_is_remembered(loose, dialogs, answer, stays):  # noqa: F811
    doc, win, path = loose
    kept = recovery_path_for(path)
    kept.parent.mkdir(parents=True, exist_ok=True)
    kept.write_text("# Lost words\n")
    os.utime(kept, (time.time() + 9, time.time() + 9))
    doc.recovery.check_after_open(path)
    assert dialogs[0].close == "later"
    dialogs[0].answer(answer)
    assert kept.exists() is stays
    assert win.editor.get_text() == "# Saved\n"


# ── I9: one writer ────────────────────────────────────────────────────────────

#: Files nobody keeps: the page a build leaves in the cache folder.
SCRATCH = {("converter.py", "html_path")}


def test_nothing_else_writes_files():
    root = Path(__file__).resolve().parent.parent / "src" / "presence"
    found = set()
    for path in root.rglob("*.py"):
        if path.name == "files.py":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr in ("write_text", "write_bytes")):
                found.add((path.relative_to(root).as_posix(),
                           ast.unparse(node.func.value)))
    assert found == SCRATCH


def test_a_source_that_cannot_be_read_leaves_the_bundle(tmp_path, monkeypatch):
    pres = _make_bundle(tmp_path)
    before = pres.read_bytes()

    def refuse(*_args, **_kw):
        raise PermissionError(errno.EACCES, "Permission denied", "pic.png")
    monkeypatch.setattr(zipfile.ZipFile, "write", refuse)
    with pytest.raises(PermissionError, match="pic.png"):
        bundle.pack(pres, tmp_path / "src", tmp_path / "src" / "slides.md")
    assert pres.read_bytes() == before
    assert not list(tmp_path.glob(".presence-*"))


# ── #37 and #38: unusual zips ─────────────────────────────────────────────────

def _odd_zip(path: Path, kind: str) -> Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("harbour/slides.md", "# A\n" * 50)
    raw = bytearray(path.read_bytes())
    here, there = raw.index(b"PK\3\4"), raw.index(b"PK\1\2")
    if kind == "locked":
        raw[here + 6] |= 1
        raw[there + 8] |= 1
    elif kind == "method":
        raw[here + 8] = raw[there + 10] = 99
    elif kind == "damaged":
        start = here + 30 + len("harbour/slides.md")
        raw[start:start + 6] = b"\xff" * 6
    elif kind == "cut":
        del raw[there - 5:]
    path.write_bytes(raw)
    return path


@pytest.mark.parametrize("kind", ["locked", "method", "damaged", "cut"])
def test_an_unusual_zip_is_refused_with_a_reason(tmp_path, kind):
    odd = _odd_zip(tmp_path / "odd.zip", kind)
    with pytest.raises(ArchiveRefused) as refused:
        with open_zip(odd) as zf:
            safe_extract(zf, tmp_path / "out", max_bytes=10 ** 6, max_entries=10)
    assert ("password" in str(refused.value)) == (kind == "locked")
    with pytest.raises(ValueError):
        theme_install.install_theme(odd, tmp_path / "themes")


@pytest.mark.parametrize("kind", ["locked", "method", "damaged", "cut"])
def test_an_unusual_bundle_says_so_and_leaves_no_folder(tmp_path, monkeypatch, kind):
    folder = tmp_path / "working"

    def make():
        folder.mkdir()
        return folder
    monkeypatch.setattr(pres_folder, "make_folder", make)
    win = FakeWindow()
    DocumentController(win).open_pres_file(_odd_zip(tmp_path / "odd.pres", kind))
    assert len(win.errors) == 1 and not folder.exists()


@pytest.mark.parametrize("when", [0, 5_000_000_000])
def test_a_file_from_any_year_goes_into_a_zip(tmp_path, when):
    pres = _make_bundle(tmp_path)
    os.utime(tmp_path / "src" / "assets" / "pic.png", (when, when))
    bundle.pack(pres, tmp_path / "src", tmp_path / "src" / "slides.md")
    assert deck_of(pres) == "# Bundled deck\n"


# ── #39: the theme editor's preview ───────────────────────────────────────────

def test_the_theme_preview_loads_nothing(gtk):
    import http.server
    from gi.repository import GLib
    from presence.slides.themes import BUILTIN_THEMES
    from presence.theme_editor import preview
    if preview.WebKit is None:
        pytest.skip("no WebKit")
    asked = []

    class Server(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path)
            self.send_response(404)
            self.end_headers()

        def log_message(self, *_args): pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    css = (f"@import url({url}/i.css); .slide {{ background: url({url}/a.png) }}"
           f"</style><img src='{url}/b.png'>"
           f"<meta http-equiv='refresh' content='0;url={url}/go'>")
    view = preview.ThemePreview()
    loaded = []
    view._webview.connect("load-changed", lambda _v, event: loaded.append(event))
    view.start(lambda: (BUILTIN_THEMES["light"], css))
    until = time.monotonic() + 10
    while (preview.WebKit.LoadEvent.FINISHED not in loaded
           and time.monotonic() < until):
        GLib.MainContext.default().iteration(False)
        time.sleep(0.002)
    settle = time.monotonic() + 0.7             # a refresh comes after the load
    while time.monotonic() < settle:
        GLib.MainContext.default().iteration(False)
        time.sleep(0.002)
    view.shut_down()
    server.shutdown()
    assert preview.WebKit.LoadEvent.FINISHED in loaded
    assert asked == []
