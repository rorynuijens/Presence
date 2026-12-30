"""
test_nothing_half_done.py — 1.25: where a file goes, and that it gets there.

What the choosers suggest and complete (#71, I40, I42), an export that is
still being written when the window closes (#72), a bundle that takes all its
files along (#73), the names of the recent files (I41), and a theme that can
not keep the others waiting (#95).
"""

import base64
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

gi = pytest.importorskip("gi")
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Gio, GLib, Gtk  # noqa: E402

from presence import file_dialogs, pres_folder  # noqa: E402
from presence.save_as import name_from  # noqa: E402
from presence.slides import limits  # noqa: E402
from tests.test_strangers_decks import _copies_of_copies  # noqa: E402
from tests.decks import save_as  # noqa: E402


def _until(true, seconds=10.0):
    """Run the main loop until *true* answers yes."""
    context, end = GLib.MainContext.default(), time.monotonic() + seconds
    while not true() and time.monotonic() < end:
        context.iteration(False)
        time.sleep(0.002)
    return true()


# ── #71: a name with a dot in it ──────────────────────────────────────────────

@pytest.mark.parametrize("typed, endings, whole", [
    ("Report v1.2", (".pres", ".md"), "Report v1.2.pres"),
    ("Talk 27.12", (".pdf",), "Talk 27.12.pdf"),
    ("talk", (".pdf",), "talk.pdf"),
    ("talk.PDF", (".pdf",), "talk.PDF"),
    ("talk.md", (".pres", ".md"), "talk.md"),
    ("talk.md", (".pdf",), "talk.md.pdf"),
])
def test_a_name_gets_its_ending(typed, endings, whole):
    assert file_dialogs.with_ending(Path("/x") / typed, endings) == Path("/x") / whole


def test_a_bundle_with_a_dot_in_its_name_is_a_bundle(tmp_path):
    import zipfile
    from presence.document_controller import DocumentController
    from tests.test_document_controller import FakeWindow
    doc = DocumentController(FakeWindow("# A\n"))
    save_as(doc, tmp_path / "Report v1.2")
    doc.packer.finish()
    assert zipfile.is_zipfile(tmp_path / "Report v1.2.pres")
    assert not (tmp_path / "Report v1.2").exists()
    doc.shut_down()
    doc.discard_pres_temp()


def test_a_completed_name_is_refused_where_only_the_chosen_one_is_written(
        monkeypatch, tmp_path):
    """Any other name there is a hidden file that nobody is told about."""
    monkeypatch.setattr(file_dialogs, "is_portal_path", lambda _path: True)
    chosen, told = [], []

    def check(name):
        file_dialogs.check_destination(None, tmp_path / name, (".pdf",),
                                       chosen.append, told.append)
    check("Talk 27.12")
    assert chosen == [] and ".pdf" in told[0]
    check("talk.pdf")
    assert chosen == [tmp_path / "talk.pdf"] and len(told) == 1


# ── I42: one file dialog ──────────────────────────────────────────────────────

def test_only_one_module_opens_a_file_dialog():
    source = Path(file_dialogs.__file__).parent
    users = {p.name for p in source.rglob("*.py")
             if "FileDialog(" in p.read_text(encoding="utf-8")
             or "FileDialog.new" in p.read_text(encoding="utf-8")}
    assert users == {"file_dialogs.py"}


def test_a_place_without_a_path_is_said_and_not_written(monkeypatch):
    shown, chosen, told = [], [], []
    monkeypatch.setattr(Gtk.FileDialog, "save",
                        lambda self, _parent, _cancel, answer: shown.append(answer))
    file_dialogs.ask_where_to_save(None, "Save", [], "talk.pdf", (".pdf",),
                                   chosen.append, told.append)

    class Phone:
        def save_finish(self, _result):
            return Gio.File.new_for_uri("mtp://phone/talk.pdf")
    shown[0](Phone(), None)
    assert chosen == [] and "talk.pdf" in told[0]


# ── I40: Save as suggests a name ──────────────────────────────────────────────

@pytest.mark.parametrize("text, name", [
    ("---\ntitle: My talk\n---\n\n# Other\n", "My talk"),
    ("# AC/DC live\n", "AC-DC live"),
    ("# ..hidden\n", "hidden"),
    ("Just words\n", ""),
    ("", ""),
    ("# " + "long " * 50, ("long " * 12).strip()),
])
def test_a_name_from_the_title(text, name):
    assert name_from(text) == name


def _suggestion(monkeypatch, docs, text=""):
    from presence import save_as
    asked = {}
    monkeypatch.setattr(save_as, "ask_where_to_save",
                        lambda _win, _title, filters, **kw: asked.update(
                            kw, filter=filters[0].get_name()))
    window = SimpleNamespace(editor=SimpleNamespace(get_text=lambda: text),
                             show_error=None)
    save_as.SaveAs(window, docs).ask()
    return asked["suggested"], asked["filter"]


def test_the_document_is_suggested_where_it_is(monkeypatch):
    here = Path("/decks/talk.md")
    docs = SimpleNamespace(display_path=here, display_name="talk.md")
    assert _suggestion(monkeypatch, docs, "# Other") == (
        here, "Markdown files")


def test_a_new_document_is_suggested_by_its_title(monkeypatch):
    docs = SimpleNamespace(display_path=None, display_name="Untitled")
    assert _suggestion(monkeypatch, docs, "# A talk") == (
        Path("A talk.pres"), "Presence bundle")
    assert _suggestion(monkeypatch, docs, "")[0] == Path("Untitled.pres")


# ── I41: recent files told apart ──────────────────────────────────────────────

def test_recent_files_with_one_name_get_their_folder(gtk):
    from presence.open_controller import menu_labels
    home = Path.home()
    assert menu_labels([home / "Work/talk.md", home / "Home/talk.md",
                        home / "my_deck.md"]) == [
        "talk.md — Work", "talk.md — Home", "my__deck.md"]
    # As many parts of the folder as it takes, and no more.
    assert menu_labels([home / "a/2026/talk.md", home / "b/2026/talk.md",
                        home / "talk.md", Path("/talk.md")]) == [
        "talk.md — a/2026", "talk.md — b/2026", "talk.md — ~", "talk.md — /"]
    assert menu_labels([home / "Talks/talk.md", home / "Old/Talks/talk.md"]) == [
        "talk.md — ~/Talks", "talk.md — Old/Talks"]


# ── #73: a file called slides.md in a folder below ────────────────────────────

def test_another_slides_md_goes_along(tmp_path):
    old, new = tmp_path / "old", tmp_path / "new"
    (old / "assets").mkdir(parents=True)
    new.mkdir()
    (old / "slides.md").write_text("the deck")
    (old / "assets" / "slides.md").write_text("mine")
    assert pres_folder.fill(new, "the deck", old / "slides.md", old) == []
    assert (new / "assets" / "slides.md").read_text() == "mine"
    assert not (new / "slides.md").exists()         # written from the editor


# ── #72: closing while an export is being written ─────────────────────────────

@pytest.fixture
def exporting(app_factory, tmp_path):
    """A window that is writing a file, and what lets it finish."""
    from presence.window import MainWindow
    win = MainWindow(application=app_factory())
    dest, go_on = tmp_path / "talk.pdf", threading.Event()
    closed = []

    def start(fail=False):
        def work():
            go_on.wait(20)
            if fail:
                raise OSError(28, "No space left")
            dest.write_bytes(b"%PDF")
        win.exports._export(dest, work)

    yield SimpleNamespace(win=win, start=start, go_on=go_on, dest=dest,
                          closed=closed, unfinished=win.exports.unfinished,
                          close=lambda: win.close_for_quit(
                              lambda: closed.append(dest.exists())))
    go_on.set()
    _until(lambda: not win.exports.unfinished)
    if not closed:
        win._close_now()


def test_closing_waits_for_the_export(exporting):
    exporting.start()
    exporting.close()
    assert exporting.closed == []
    assert "talk.pdf" in exporting.unfinished._question.get_heading()
    exporting.go_on.set()
    assert _until(lambda: exporting.closed)
    assert exporting.closed == [True]


def test_the_close_button_waits_too(exporting):
    exporting.start()
    assert exporting.win._on_close_request(exporting.win) is True
    assert exporting.unfinished._question is not None


def test_a_failed_export_keeps_the_window(exporting):
    exporting.start(fail=True)
    exporting.close()
    exporting.go_on.set()
    assert _until(lambda: exporting.unfinished._question is None)
    assert exporting.closed == []


@pytest.mark.parametrize("answer, closes", [("stay", False), ("close", True)])
def test_the_writer_can_choose(exporting, answer, closes):
    exporting.start()
    exporting.close()
    exporting.unfinished._question.emit("response", answer)
    assert bool(exporting.closed) is closes
    exporting.go_on.set()
    _until(lambda: not exporting.unfinished)
    _until(lambda: False, 0.05)
    assert bool(exporting.closed) is closes         # nothing closes it later


def test_an_export_waiting_for_its_build_counts(exporting, monkeypatch):
    waits = {}
    monkeypatch.setattr(exporting.win.builds, "with_current_build",
                        lambda run, on_wait: waits.update(run=run, on_wait=on_wait)
                        or on_wait(True))
    exporting.go_on.set()
    exporting.win.exports._export_built(
        exporting.dest, lambda dest: exporting.win.exports._export(
            dest, lambda: dest.write_bytes(b"%PDF") and None))
    exporting.close()
    assert exporting.closed == []
    waits["on_wait"](False)
    waits["run"]()
    assert _until(lambda: exporting.closed)
    assert exporting.closed == [True]


def test_an_export_whose_build_failed_keeps_the_window(exporting, monkeypatch):
    waits = {}
    monkeypatch.setattr(exporting.win.builds, "with_current_build",
                        lambda run, on_wait: waits.update(on_wait=on_wait)
                        or on_wait(True))
    exporting.win.exports._export_built(exporting.dest, lambda dest: None)
    exporting.close()
    waits["on_wait"](False)
    assert _until(lambda: exporting.unfinished._question is None)
    assert exporting.closed == []


# ── #95: a theme that is endless to draw ──────────────────────────────────────

_SVG = base64.b64encode(_copies_of_copies().encode()).decode()
ENDLESS = f".slide {{ background: url(data:image/svg+xml;base64,{_SVG}) }}"


def test_an_endless_theme_does_not_keep_the_others_waiting(tmp_path, monkeypatch):
    pytest.importorskip("weasyprint")
    import dataclasses
    from presence import theme_manager_ui as tmu
    from presence.slides.themes import BUILTIN_THEMES

    monkeypatch.setattr(limits, "LIVE_SECONDS", 4.0)
    monkeypatch.setattr(tmu.GLib, "get_user_cache_dir", lambda: str(tmp_path))
    monkeypatch.setattr(tmu.GLib, "idle_add", lambda fn, *args: fn(*args))
    fine = BUILTIN_THEMES["light"]
    hostile = dataclasses.replace(fine, slug="hostile")
    plain = tmu.sample_css
    monkeypatch.setattr(tmu, "sample_css", lambda theme, ratio: plain(
        theme, ratio, ENDLESS if theme is hostile else None))

    cache, got = tmu.ThumbCache(), {}

    def ask(theme):
        cache._load_or_render(theme, "16:9",
                              lambda png: got.update({theme.slug: png}))

    began = time.monotonic()
    first = threading.Thread(target=ask, args=(hostile,), daemon=True)
    first.start()
    ask(fine)
    first.join(20)
    assert time.monotonic() - began < 15
    assert got["hostile"] is None
    assert got[fine.slug].startswith(b"\x89PNG")
    # It is not tried again, so the next one waits for nothing.
    began = time.monotonic()
    ask(hostile)
    assert time.monotonic() - began < 1


def test_the_theme_editor_draws_in_a_process_and_ends_it(gtk):
    from gi.repository import Adw
    from presence.slides.live import LiveProcess
    from presence.slides.worker import Stopped
    from presence.theme_editor import ThemeEditor
    editor = ThemeEditor(Adw.Window())
    live = editor._preview._live
    assert isinstance(live, LiveProcess)
    editor.emit("closed")
    with pytest.raises(Stopped):
        live.render("", "", "", None, (1, 1), 1)
