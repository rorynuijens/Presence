"""
test_handing_over.py — Release 1.20: what leaves Presence, and what stays.

An export says what is wrong with the deck, shows each slide once if asked, and
cannot be taken over by a stylesheet.  Nothing a crash left behind stays, and
the command line never writes over a deck.
"""

import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

from presence.model import parse_deck
from presence.slides.bundle import referenced_files
from presence.slides.diagnostics import Problem
from presence.slides.html import deck_to_html
from presence.slides.sources import SourcePolicy

STEPPED = "# Title\n\n---\n\n## Points\n\nFirst\n\n+++\n\nSecond\n\n+++\n\nThird\n"


# ── #55: a stylesheet stays a stylesheet ─────────────────────────────────────

@pytest.mark.parametrize("end", ["</style>", "</STYLE >", "</style\n>"])
def test_a_stylesheet_cannot_end_itself(end):
    css = f'p {{}} {end}<meta http-equiv="refresh" content="0;url=//evil">'
    page, _ = deck_to_html(parse_deck("# One\n"), css, None)
    inside = re.search(r"<style>(.*?)</style\s*>", page, re.S | re.I)[1]
    assert "http-equiv=\"refresh\"" in inside
    assert len(re.findall(r"</style\s*>", page, re.I)) == 1


def test_a_picture_in_a_stylesheet_keeps_its_own_style():
    """The backslash is CSS's own way to write the same character."""
    tinycss2 = pytest.importorskip("tinycss2")
    css = "p { background: url(\"data:image/svg+xml,<svg><style>a{}</style></svg>\") }"
    page, _ = deck_to_html(parse_deck("# One\n"), css, None)
    held = page.split("<style>", 1)[1].split("</style>", 1)[0]

    def address(sheet):
        rule = tinycss2.parse_stylesheet(sheet, skip_whitespace=True)[0]
        return next(t.arguments[0].value for t in rule.content
                    if t.type == "function")
    assert address(held) == address(css)


# ── #56: %20 in a picture's address ──────────────────────────────────────────

def _picture(path: Path, size=(300, 200)) -> None:
    from PIL import Image
    Image.new("RGB", size, "red").save(path)


def _page(folder, address):
    page, info = deck_to_html(
        parse_deck(f"# One\n\nwords\n\n![x]({address})\n"), "", None,
        base_url=str(folder), sources=SourcePolicy(folder))
    return re.search(r'<img src="([^"]*)"', page)[1], info[0]


def test_a_space_may_be_written_as_a_code(tmp_path):
    _picture(tmp_path / "my photo.png")
    src, info = _page(tmp_path, "my%20photo.png")
    assert src == "my%20photo.png"
    assert info["missing_images"] == []


def test_a_file_really_called_that_comes_first(tmp_path):
    _picture(tmp_path / "my photo.png")
    _picture(tmp_path / "my%20photo.png")
    assert _page(tmp_path, "my%20photo.png")[0] == "my%2520photo.png"


def test_a_filter_finds_the_file_too(tmp_path):
    _picture(tmp_path / "my photo.png")
    page, _ = deck_to_html(
        parse_deck("# One\n\nwords\n\n![x](my%20photo.png){sepia}\n"), "", None,
        base_url=str(tmp_path), sources=SourcePolicy(tmp_path))
    assert '<img src="data:image/jpeg' in page


def test_a_missing_one_is_named_as_it_was_written(tmp_path):
    assert _page(tmp_path, "no%20photo.png")[1]["missing_images"] == ["no%20photo.png"]


@pytest.mark.parametrize("address", [
    "..%2Fsecret.png", "%2e%2e/secret.png", "a%00.png", "%2e%2e%2fsecret.png"])
def test_a_code_is_no_way_out_of_the_folder(tmp_path, address):
    deck = tmp_path / "deck"
    deck.mkdir()
    _picture(tmp_path / "secret.png")
    policy = SourcePolicy(deck)
    assert policy.as_named(address) == address
    _page(deck, address)
    assert referenced_files(f"# One\n\n![x]({address})\n", deck) == []


def test_such_a_picture_travels_with_the_deck(tmp_path):
    _picture(tmp_path / "my photo.png")
    assert referenced_files("# One\n\n![x](my%20photo.png)\n", tmp_path) == [
        (tmp_path / "my photo.png").resolve()]


# ── #61: the command line and the deck ───────────────────────────────────────

def _cli(*argv):
    return subprocess.run(
        [sys.executable, "-c", "from presence.slides.cli import main; main()",
         *map(str, argv)], capture_output=True, text=True)


def test_the_cli_does_not_write_over_a_deck(tmp_path):
    pytest.importorskip("weasyprint")
    deck, other = tmp_path / "a.md", tmp_path / "b.md"
    deck.write_text("# A\n")
    other.write_text("# B\n")
    link = tmp_path / "link.pdf"
    link.symlink_to(deck)

    for output in (deck, link, other):
        done = _cli(deck, output)
        assert done.returncode == 1 and "Nothing was written" in done.stderr
    assert (deck.read_text(), other.read_text()) == ("# A\n", "# B\n")

    # A PDF is there to be replaced, and an empty file holds nothing.
    out = tmp_path / "out.pdf"
    for start in (b"", b"%PDF-1.4 old"):
        out.write_bytes(start)
        assert _cli(deck, out).returncode == 0
        assert out.read_bytes().startswith(b"%PDF-1.7")


# ── #57: what a crash leaves behind ──────────────────────────────────────────

@pytest.fixture
def scratch():
    pytest.importorskip("gi")
    import presence.scratch as scratch
    return scratch


_CRASH = """
import os, sys
from pathlib import Path
import presence.scratch as scratch
print(scratch.make(Path(sys.argv[1])), flush=True)
sys.stdin.read()
os._exit(1)
"""


def test_only_a_folder_nobody_has_is_cleared(tmp_path, scratch):
    mine = scratch.make(tmp_path)
    other = subprocess.Popen([sys.executable, "-c", _CRASH, str(tmp_path)],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             text=True)
    theirs = Path(other.stdout.readline().strip())
    (theirs / "slides.md").write_text("private")
    unrelated = tmp_path / "presence-older"
    unrelated.mkdir()

    scratch.clear_abandoned(tmp_path)
    assert mine.is_dir() and theirs.is_dir()

    other.communicate()                 # it ends without tidying up
    scratch.clear_abandoned(tmp_path)
    assert mine.is_dir() and not theirs.exists() and unrelated.is_dir()

    scratch.remove(mine)
    assert not mine.exists() and mine not in scratch._held


def test_a_link_is_not_followed(tmp_path, scratch):
    precious = tmp_path / "precious"
    precious.mkdir()
    (precious / "file").write_text("x")
    (tmp_path / "presence-open-link").symlink_to(precious)
    scratch.clear_abandoned(tmp_path)
    assert (precious / "file").exists()


def _crashed(scratch, folder) -> None:
    os.close(scratch._held.pop(folder))


def test_a_folder_with_unsaved_work_waits(scratch):
    """A picture pasted since the last save is in the working folder only."""
    from presence import pres_folder, session
    folder = pres_folder.make_folder()
    (folder / "slides.md").write_text("# saved\n")
    past = time.time() - 60
    os.utime(folder / "slides.md", (past, past))
    autosave = session.recovery_dir() / "talk_1.md"
    autosave.parent.mkdir(parents=True)
    autosave.write_text("# saved\n\n![](assets/pasted.png)\n")
    _crashed(scratch, folder)

    pres_folder.clear_abandoned()
    assert folder.is_dir()
    autosave.unlink()                   # restored and saved, or discarded
    pres_folder.clear_abandoned()
    assert not folder.exists()


def test_a_crashed_windows_builds_are_cleared(scratch):
    from presence.build_file import clear_abandoned
    from presence.converter import Converter
    conv = Converter()
    page = conv._cache_file(".html")
    page.write_text("private")
    clear_abandoned()
    assert page.exists()
    _crashed(scratch, page.parent)
    clear_abandoned()
    assert not page.exists()
    # And a cache that was emptied under a window is made again.
    assert conv._cache_file(".html").parent.is_dir()
    conv.discard_cache_files()


# ── The exports ──────────────────────────────────────────────────────────────

@pytest.fixture
def exports():
    pytest.importorskip("gi")
    from tests.test_export_controller import _drain_idle, controller
    made, win = controller(STEPPED)
    return made, win, _drain_idle


def test_an_export_says_what_is_wrong_with_the_deck(tmp_path, exports):
    made, win, wait = exports
    problems = [Problem("Picture not found: a.png (slide 1).", 0), Problem("b")]
    made._export(tmp_path / "talk.pdf", lambda: None, problems)
    wait()
    assert win.toasts == ["Exported “talk.pdf”. The presentation has 2 problems."]
    assert win.labels == ["Show…"]
    win.buttons[0]()
    assert win.listed == [problems]


def test_a_pdf_of_its_own_finds_its_own_problems(tmp_path, exports):
    pytest.importorskip("weasyprint")
    from presence.converter import Converter
    made, win, wait = exports
    win.editor._text = "# One\n\nwords\n\n![x](gone.png)\n"
    win.documents.base_dir = tmp_path
    win.converter = Converter()
    made.write_slides_pdf(tmp_path / "talk.pdf")
    wait()
    assert win.toasts == ["Exported “talk.pdf”. The presentation has 1 problem."]


def test_the_handout_uses_the_pictures_the_build_drew(tmp_path, exports, monkeypatch):
    pytest.importorskip("weasyprint")
    import presence.slides.handout as handout
    made, win, wait = exports
    given = []
    real = handout.build_handout_html
    monkeypatch.setattr(handout, "build_handout_html",
                        lambda info, pngs, meta: given.append(pngs) or real(info, [], meta))
    win.builds.slide_info = [{"title": "One", "notes": "Hello"}]
    win.builds.thumbnails = [b"drawn by the build"]
    made.write_handout(tmp_path / "h.pdf")      # there is no built PDF to read
    wait()
    assert given == [[b"drawn by the build"]]
    assert (tmp_path / "h.pdf").read_bytes().startswith(b"%PDF")


@pytest.mark.parametrize("with_steps, copies", [(True, 3), (False, 1)])
def test_a_web_page_can_hold_each_slide_once(tmp_path, exports, with_steps, copies):
    pytest.importorskip("weasyprint")
    from presence.converter import Converter
    from tests.test_right_pdf import run_build
    made, win, wait = exports
    win.converter = conv = Converter()
    run_build(conv, STEPPED, tmp_path, tmp_path / "talk.pdf")
    win.documents.base_dir = tmp_path
    win.builds.built_text = STEPPED
    win.builds.html_uri = conv._cache_file(".html").as_uri()

    made.write_html(tmp_path / "talk.html", with_steps)
    wait()

    body = (tmp_path / "talk.html").read_text().split("</style>", 1)[1]
    assert body.count("<h2") == copies
    assert ("not-yet" in body) == with_steps
    assert body.count("Third") == copies
    conv.discard_cache_files()


def test_exporting_html_or_pdf_asks_about_steps(gtk, exports, monkeypatch):
    """The real question, up to the file dialog."""
    from gi.repository import Adw
    made, _win, _wait = exports
    shown, chosen = [], []
    monkeypatch.setattr(Adw.AlertDialog, "present",
                        lambda self, _parent: shown.append(self))
    monkeypatch.setattr(made, "_ask_save_path",
                        lambda **how: chosen.append(how["suffix"]))
    for export, suffix in ((made.export_pdf, ".pdf"), (made.export_html, ".html")):
        export()
        assert chosen == []
        shown[-1].emit("response", "slides")
        assert chosen.pop() == suffix
        shown[-1].emit("response", "cancel")
        assert chosen == []
    assert shown[0].get_body() != shown[1].get_body()
