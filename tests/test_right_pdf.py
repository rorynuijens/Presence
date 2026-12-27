"""
test_right_pdf.py — A build and an export each keep to their own file.

*  A build writes over nothing but a build: not over a PDF somebody else put
   beside the deck, and not over one that was exported.
*  Opening a second deck while the first is being built leaves nothing of the
   first in the window.
"""

import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from presence.build_file import (_KEEP_SECONDS, clear_abandoned, is_build,
                                 without_mark, write_build)


def run_build(converter, text, base_dir, output, replace=False) -> None:
    """One whole build, on this thread."""
    from presence.converter import _Request
    app, sites = converter.settings
    converter._run(_Request(text, base_dir, output, app, sites, None, replace))


def _build(folder, beside, **how):
    return write_build(b"%PDF build", beside, lambda: folder / "spare.pdf", **how)


# ── Which file a build may replace ───────────────────────────────────────────

def test_a_build_goes_beside_the_deck_and_replaces_itself(tmp_path):
    beside = tmp_path / "talk.pdf"
    assert _build(tmp_path, beside) == beside
    assert is_build(beside)
    assert _build(tmp_path, beside) == beside
    assert not (tmp_path / "spare.pdf").exists()


@pytest.mark.parametrize("contents", [
    b"%PDF-1.7 somebody else's", b"", b"x",
    b"%PDF build\n%Presence build\nnotes a viewer added\n%%EOF\n",
])
def test_any_other_file_is_left_alone(tmp_path, contents):
    beside = tmp_path / "report.pdf"
    beside.write_bytes(contents)

    assert _build(tmp_path, beside) == tmp_path / "spare.pdf"

    assert beside.read_bytes() == contents


def test_a_link_to_nowhere_and_a_folder_are_left_alone(tmp_path):
    link, folder = tmp_path / "link.pdf", tmp_path / "folder.pdf"
    link.symlink_to(tmp_path / "unmounted" / "talk.pdf")
    folder.mkdir()
    for beside in (link, folder):
        assert _build(tmp_path, beside) == tmp_path / "spare.pdf"


def test_a_bundles_own_pdf_is_replaced_whoever_wrote_it(tmp_path):
    """Bundles from before 1.16 hold a build without the mark."""
    beside = tmp_path / "slides.pdf"
    beside.write_bytes(b"%PDF from 1.15")
    assert _build(tmp_path, beside, replace=True) == beside


def test_an_exported_copy_is_not_a_build(tmp_path):
    beside = _build(tmp_path, tmp_path / "talk.pdf")
    beside.write_bytes(without_mark(beside.read_bytes()))
    assert beside.read_bytes() == b"%PDF build"
    assert _build(tmp_path, beside) == tmp_path / "spare.pdf"


def test_an_older_presences_cache_files_are_cleared_after_a_month():
    import os
    from presence import scratch
    folder = scratch.cache_folder()
    folder.mkdir(parents=True)
    old, new, other = (folder / n for n in ("build-a.pdf", "build-b.pdf", "x.pdf"))
    for path in (old, new, other):
        path.write_bytes(b"")
    past = time.time() - _KEEP_SECONDS - 60
    os.utime(old, (past, past))
    os.utime(other, (past, past))

    clear_abandoned()

    assert sorted(folder.iterdir()) == sorted([new, other])


def test_the_mark_does_not_stop_a_reader(tmp_path):
    weasyprint = pytest.importorskip("weasyprint")
    pytest.importorskip("gi")
    from presence.slides.thumbnails_render import PdfPages
    pdf = weasyprint.HTML(string="<p>One").write_pdf()
    path = write_build(pdf, tmp_path / "talk.pdf", None)
    assert PdfPages.from_path(path).n_pages == 1


# ── The coordinator ──────────────────────────────────────────────────────────

def _coordinator(tmp_path):
    from tests.test_build_queue import _setup
    return _setup(tmp_path)


def _opened(coord, win, path, text):
    """What DocumentController does with the window's builds."""
    win.documents.file_path = path
    coord.document_opened()
    win.editor._text = text


def test_the_first_decks_build_leaves_nothing_in_the_second(tmp_path):
    coord, win = _coordinator(tmp_path)
    exported, busy = [], []
    coord.with_current_build(lambda: exported.append(True), on_wait=busy.append)
    win.converter.slide_info = [{"title": "of the first"}]
    win.converter.problems = ["of the first"]

    _opened(coord, win, tmp_path / "second.md", "second")
    assert busy == [True, False]                # its export is let go
    win.converter.finish()

    assert coord.built_pdf is None and coord.built_text is None
    assert coord.slide_info == [] and coord.html_uri == ""
    assert win.messages.problems is None
    assert not coord.converting and win.present_button.sensitive
    assert exported == []


def test_the_first_decks_failure_is_not_the_seconds(tmp_path):
    coord, win = _coordinator(tmp_path)
    coord.trigger()
    _opened(coord, win, tmp_path / "second.md", "second")
    coord.trigger()                             # waits for the first

    win.converter.finish(ok=False)
    assert win.messages.said is None
    win.converter.finish()

    assert coord.built_text == "second"


def test_two_decks_with_the_same_words_are_still_two(tmp_path):
    coord, win = _coordinator(tmp_path)
    coord.trigger()
    _opened(coord, win, tmp_path / "second.md", "first")
    win.converter.finish()
    assert coord.state() == "stale"


def test_the_writer_is_told_once_that_a_pdf_was_left_alone(tmp_path):
    coord, win = _coordinator(tmp_path)
    (tmp_path / "talk.pdf").write_bytes(b"%PDF mine")
    for _ in range(2):
        coord.trigger()
        win.converter.finish()                  # says it built elsewhere
    assert len(win.toasts) == 1 and "talk.pdf" in win.toasts[0]


def test_an_export_over_the_built_pdf_makes_the_next_use_build_again(tmp_path):
    """Else Present would open the handout that was exported there."""
    from tests.test_build_coordinator import coordinator
    coord, win = coordinator("same", built="same")
    ran = []
    coord.with_current_build(lambda: ran.append(1))
    coord.built_pdf.write_bytes(b"%PDF a handout")
    coord.with_current_build(lambda: ran.append(2))
    assert ran == [1] and win.triggered == 1


# ── The converter ────────────────────────────────────────────────────────────

def test_the_real_builds_of_two_decks_and_an_export(tmp_path, monkeypatch):
    pytest.importorskip("weasyprint")
    pytest.importorskip("gi")
    import presence.converter as module
    from gi.repository import GLib
    monkeypatch.setattr(module.GLib, "get_user_cache_dir",
                        lambda: str(tmp_path / "cache"))
    conv, landed = module.Converter(), []
    conv.connect("conversion-complete", lambda c, _n, _s, pdf, _html:
                 landed.append((c.building_for, c.building_text, Path(pdf))))
    mine = tmp_path / "a.pdf"
    mine.write_bytes(b"%PDF mine")

    conv.convert("# A", tmp_path, mine, asked_for="a")
    conv.convert("# lost", tmp_path, mine, asked_for="a")
    conv.convert("# B", tmp_path, tmp_path / "b.pdf", asked_for="b")
    deadline = time.monotonic() + 60
    while len(landed) < 2 and time.monotonic() < deadline:
        GLib.MainContext.default().iteration(False)
        time.sleep(0.005)

    (first, second) = landed
    assert first[:2] == ("a", "# A") and second == ("b", "# B", tmp_path / "b.pdf")
    assert mine.read_bytes() == b"%PDF mine"
    assert first[2].parent.parent == tmp_path / "cache" / "presence" and is_build(first[2])
    conv.discard_cache_files()
    assert not first[2].exists() and second[2].exists()


# ── How an export goes ───────────────────────────────────────────────────────

def _exports():
    from tests.test_export_controller import controller
    return controller("# One\n")


def _wait():
    from tests.test_export_controller import _drain_idle
    _drain_idle()


@pytest.mark.parametrize("error, reason", [
    (ValueError("a broken picture"), "a broken picture"),
    (OSError(28, "No space left on device", "/a/talk.html"), "No space left on device"),
])
def test_whatever_goes_wrong_the_button_stops_spinning(tmp_path, error, reason):
    exports, win = _exports()

    def work():
        raise error
    exports._export(tmp_path / "talk.html", work)
    _wait()

    assert win.busy == [True, False]
    assert win.toasts == [f"Could not export “talk.html”: {reason}"]
    assert win.buttons == [None]


def test_every_export_offers_to_open_what_it_made(tmp_path, monkeypatch):
    import presence.export_controller as module
    opened = []
    monkeypatch.setattr(module, "open_on_desktop",
                        lambda _win, path, _error: opened.append(path))
    exports, win = _exports()
    exports.write_script(tmp_path / "talk.md", "markdown")
    _wait()
    win.buttons[0]()
    assert opened == [tmp_path / "talk.md"]


def test_images_are_written_as_they_are_drawn(tmp_path, monkeypatch):
    import presence.slides.thumbnails_render as render
    out, on_disk, threads = tmp_path / "out", [], []
    out.mkdir()

    class Pages:
        n_pages = 3
        def __init__(self, _pdf): pass
        def render(self, _page, _width):
            on_disk.append(len(list(out.iterdir())))
            threads.append(threading.current_thread())
            return b"png"
    monkeypatch.setattr(render, "PdfPages", Pages)
    exports, win = _exports()
    win.builds = SimpleNamespace(slide_info=[], problems=[], built_pdf=_build(
        tmp_path, tmp_path / "talk.pdf"))

    exports.write_images(out)
    _wait()

    assert on_disk == [0, 1, 2]
    assert threading.main_thread() not in threads


def test_images_stop_at_a_full_disk(tmp_path, monkeypatch):
    import presence.export_controller as module
    from tests.test_export_controller import drawing
    asked = drawing(monkeypatch, [b"1", b"2", b"3"])

    def full(*_args, **_how):
        raise OSError(28, "No space left on device")
    exports, win = _exports()
    win.builds.built_pdf = _build(tmp_path, tmp_path / "talk.pdf")
    monkeypatch.setattr(module, "write_file", full)

    exports.write_images(tmp_path)
    _wait()

    assert asked == [0]
    assert "No space left" in win.toasts[0]
