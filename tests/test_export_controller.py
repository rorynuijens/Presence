"""
test_export_controller.py — Handing a deck to someone else.

The four export formats all end in a file being written somewhere the writer
chose, and three of the four are made out of the built PDF rather than out of
the Markdown.  These drive the part after the file dialog — which is where
everything that can go wrong lives — against a stand-in window, because GTK 4
widgets cannot be built under this suite's conftest.

The dialog itself is exercised through _ask_save_path's response handler,
driven with a fake Gtk.FileDialog result, so the suffix defaulting and the
writability refusal are covered without a display.
"""

from pathlib import Path
from types import SimpleNamespace


import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, GLib

from presence.build_file import write_build
from presence.export_controller import ExportController


class FakeEditor:
    def __init__(self, text: str = "") -> None:
        self._text = text

    def get_text(self) -> str:
        return self._text


class FakeDocuments:
    """Where the document is — the document controller's state, stood in for."""

    def __init__(self) -> None:
        self.file_path   = None
        self.pres_path   = None
        self.base_dir    = None

    @property
    def display_path(self):
        return self.pres_path or self.file_path


class FakeBuilds:
    """The build, as far as the export controller can see it."""

    def __init__(self, win) -> None:
        self._win = win
        self.html_uri = None
        self.built_text = ""
        self.slide_info = []
        self.thumbnails = []
        self.problems = []
        self.built_pdf = None

    def with_current_build(self, action, on_wait=None):
        # The real one may defer; here it runs, so the test sees the result.
        self._win.deferred.append(action)
        if on_wait is not None:
            on_wait(True)
            action()
            on_wait(False)
        else:
            action()


class FakeConverter:
    """The converter as Export HTML sees it: the built page, made whole."""

    def self_contained_html(self, html_path, text, base_dir):
        from presence.slides.self_contained import self_contained
        from presence.slides.sources import SourcePolicy
        page = Path(html_path).read_text(encoding="utf-8")
        return self_contained(page, SourcePolicy(base_dir), None)


class FakeWindow:
    """Everything ExportController asks a window for — none of it private."""

    def __init__(self, text: str = "") -> None:
        self.editor    = FakeEditor(text)
        self.documents = FakeDocuments()
        self.builds    = FakeBuilds(self)
        self.converter = FakeConverter()
        self.listed = []
        self.messages = SimpleNamespace(open_list=self.listed.append)
        self.toasts = []
        self.errors = []
        self.buttons = []
        self.labels = []
        self.converts = 0
        self.deferred = []
        self.busy = []
        self.dialogs = []

    def show_toast(self, message, timeout=None, button=None, on_button=None):
        self.toasts.append(message)
        self.labels.append(button)
        self.buttons.append(on_button)
    def show_error(self, message):              self.errors.append(message)
    def export_busy(self, busy):                self.busy.append(busy)
    def hold_file_dialog(self, dialog):         self.dialogs.append(dialog)


class FakeGFile:
    def __init__(self, path): self._path = path
    def get_path(self):       return str(self._path) if self._path else None


class FakeDialog:
    """Stands in for Gtk.FileDialog once the writer has answered it."""

    def __init__(self, path=None, cancelled: bool = False):
        self._path = path
        self._cancelled = cancelled

    def save_finish(self, _result):
        if self._cancelled:
            raise GLib.Error("cancelled")
        return FakeGFile(self._path)


def drawing(monkeypatch, pngs) -> list:
    """Have the slides drawn as *pngs*, and note which pages are asked for."""
    import presence.slides.thumbnails_render as tr
    asked, left = [], list(pngs)

    class Pages:
        n_pages = len(pngs)

        def __init__(self, _pdf): pass

        def render(self, page, _width_px):
            asked.append(page)
            return left.pop(0)

    monkeypatch.setattr(tr, "PdfPages", Pages)
    return asked


def controller(text: str = "") -> tuple:
    win = FakeWindow(text)
    return ExportController(win), win


def answer(exports, chosen, suffix=".pdf", **kwargs) -> list:
    """
    Run the real _ask_save_path, then answer its dialog with *chosen*.

    Gtk.FileDialog is not a widget, so it constructs fine without a display;
    only its save() needs standing in for, to hand back the callback that the
    writer's answer would have triggered.
    """
    captured = {}
    original_save = Gtk.FileDialog.save
    Gtk.FileDialog.save = lambda self, parent, cancellable, cb: captured.setdefault("cb", cb)
    try:
        got = []
        exports._ask_save_path(
            title="Export", suffix=suffix, filter_label="files",
            initial_name="deck", on_chosen=got.append, **kwargs,
        )
        captured["cb"](FakeDialog(chosen), None)
        return got
    finally:
        Gtk.FileDialog.save = original_save


# ── Choosing where to save ────────────────────────────────────────────────────

def test_a_missing_suffix_is_filled_in(tmp_path):
    exports, _win = controller()

    got = answer(exports, tmp_path / "deck", suffix=".pdf")

    assert got == [tmp_path / "deck.pdf"]


def test_a_suffix_the_writer_typed_is_left_alone(tmp_path):
    exports, _win = controller()

    got = answer(exports, tmp_path / "deck.PDF", suffix=".pdf")

    assert got == [tmp_path / "deck.PDF"]


def test_cancelling_the_dialog_does_nothing(tmp_path):
    exports, win = controller()
    captured = {}
    original_save = Gtk.FileDialog.save
    Gtk.FileDialog.save = lambda self, p, c, cb: captured.setdefault("cb", cb)
    try:
        got = []
        exports._ask_save_path(title="Export", suffix=".pdf",
                               filter_label="files", initial_name="deck",
                               on_chosen=got.append)
        captured["cb"](FakeDialog(cancelled=True), None)
    finally:
        Gtk.FileDialog.save = original_save

    assert got == []
    assert win.toasts == [] and win.errors == []


def test_an_unwritable_folder_is_refused_before_any_work(tmp_path):
    """Better to say so now than to fail after a build (#67)."""
    exports, win = controller()

    got = answer(exports, tmp_path / "nowhere" / "deck.pdf")

    assert got == []
    assert any("permission denied" in t for t in win.toasts)


def test_a_completed_name_that_is_taken_is_asked_about(tmp_path, monkeypatch):
    """The chooser asked about "deck", which is not the file that would go."""
    import presence.export_controller as ec
    asked = []
    monkeypatch.setattr(ec, "ask_replace_file",
                        lambda _win, name, on_replace: asked.append((name, on_replace)))
    (tmp_path / "deck.pdf").write_bytes(b"%PDF mine")
    exports, _win = controller()

    got = answer(exports, tmp_path / "deck")

    assert got == [] and asked[0][0] == "deck.pdf"
    asked[0][1]()
    assert got == [tmp_path / "deck.pdf"]


def test_the_dialog_clears_the_window_s_handle_on_it(tmp_path):
    """A handle still held would keep the dialog alive after it closed."""
    exports, win = controller()

    answer(exports, tmp_path / "deck.pdf")

    assert win.dialogs[-1] is None, "the window was never told to let go"


# ── Reading the built PDF ─────────────────────────────────────────────────────

def test_an_export_whose_pdf_vanished_says_so(tmp_path):
    exports, win = controller()
    win.builds.built_pdf = tmp_path / "gone.pdf"      # never written

    assert exports._read_built_pdf() is None
    assert "Could not read the built PDF" in win.toasts[0]


# ── PDF ───────────────────────────────────────────────────────────────────────

def test_exporting_a_pdf_copies_the_build(tmp_path):
    exports, win = controller()
    win.builds.built_pdf = write_build(b"%PDF the deck", tmp_path / "talk.pdf", None)
    dest = tmp_path / "handed-over.pdf"

    exports.write_pdf(dest)
    _drain_idle()

    assert dest.read_bytes() == b"%PDF the deck"
    assert win.toasts == ["Exported “handed-over.pdf”"]
    assert win.busy == [True, False]


# ── HTML ──────────────────────────────────────────────────────────────────────

def test_exporting_html_copies_the_built_file(tmp_path):
    built = tmp_path / "built.html"
    built.write_text("<html>the deck</html>")
    dest = tmp_path / "out.html"
    exports, win = controller()
    win.builds.html_uri = built.as_uri()

    exports.write_html(dest)
    _drain_idle()

    assert dest.read_text() == "<html>the deck</html>"
    assert any("Exported “out.html”" in t for t in win.toasts)


def test_exporting_html_reports_a_failure_instead_of_raising(tmp_path):
    exports, win = controller()
    win.builds.html_uri = (tmp_path / "never-built.html").as_uri()

    exports.write_html(tmp_path / "out.html")
    _drain_idle()

    assert any("Could not export “out.html”" in t for t in win.toasts)


# ── Images ────────────────────────────────────────────────────────────────────

def test_exporting_images_writes_one_png_per_slide(tmp_path, monkeypatch):
    drawing(monkeypatch, [b"one", b"two", b"three"])

    pdf = tmp_path / "talk.pdf"
    pdf.write_bytes(b"%PDF")
    folder = tmp_path / "out"
    folder.mkdir()

    exports, win = controller()
    win.builds.built_pdf = pdf
    win.documents.file_path = tmp_path / "talk.md"

    exports.write_images(folder)
    _drain_idle()

    names = sorted(p.name for p in folder.iterdir())
    assert names == ["talk_01.png", "talk_02.png", "talk_03.png"]
    assert any("Exported 3 images" in t for t in win.toasts)


def test_a_slide_that_failed_to_render_is_skipped_not_written(tmp_path, monkeypatch):
    drawing(monkeypatch, [b"one", None, b"three"])
    pdf = tmp_path / "talk.pdf"
    pdf.write_bytes(b"%PDF")
    folder = tmp_path / "out"
    folder.mkdir()

    exports, win = controller()
    win.builds.built_pdf = pdf
    win.documents.file_path = tmp_path / "talk.md"

    exports.write_images(folder)
    _drain_idle()

    assert sorted(p.name for p in folder.iterdir()) == ["talk_01.png", "talk_03.png"]
    assert win.toasts == ["Exported to “out”, but could not draw slide 2"]


def test_image_names_follow_the_bundle_rather_than_the_markdown(tmp_path, monkeypatch):
    """A .pres is what the writer thinks they are editing, so it names the files."""
    drawing(monkeypatch, [b"one"])
    pdf = tmp_path / "slides.pdf"
    pdf.write_bytes(b"%PDF")
    folder = tmp_path / "out"
    folder.mkdir()

    exports, win = controller()
    win.builds.built_pdf = pdf
    win.documents.file_path = tmp_path / "slides.md"
    win.documents.pres_path = tmp_path / "My Talk.pres"

    exports.write_images(folder)
    _drain_idle()

    assert [p.name for p in folder.iterdir()] == ["My Talk_01.png"]


# ── Handout ───────────────────────────────────────────────────────────────────

def _drain_idle(timeout: float = 10.0) -> None:
    """
    Wait for the export's worker thread, then run what it queued back.

    The exports do their writing on a background thread and report on the
    main loop, so a test has to give both a turn.
    """
    import threading
    import time
    deadline = time.monotonic() + timeout
    for t in threading.enumerate():
        if t is not threading.current_thread() and t.daemon:
            t.join(timeout=max(0.0, deadline - time.monotonic()))
    ctx = GLib.MainContext.default()
    while ctx.pending():
        ctx.iteration(False)


# ── Overflow pages ────────────────────────────────────────────────────────────

def test_an_export_asks_for_the_pages_the_build_measured(tmp_path, monkeypatch):
    """
    A slide whose text overflows leaves a continuation page behind it, so the
    exports must ask for the pages the build recorded rather than assume one
    page per slide.
    """
    asked = drawing(monkeypatch, [b"a", b"b"])
    pdf = tmp_path / "talk.pdf"
    pdf.write_bytes(b"%PDF")
    folder = tmp_path / "out"
    folder.mkdir()

    exports, win = controller()
    win.builds.built_pdf = pdf
    win.documents.file_path = tmp_path / "talk.md"
    win.builds.slide_info = [{"page_index": 0}, {"page_index": 2}]   # slide 1 spilled

    exports.write_images(folder)
    _drain_idle()

    assert asked == [0, 2]


def test_a_build_that_never_recorded_pages_falls_back(tmp_path, monkeypatch):
    asked = drawing(monkeypatch, [b"a"])
    pdf = tmp_path / "talk.pdf"
    pdf.write_bytes(b"%PDF")
    folder = tmp_path / "out"
    folder.mkdir()

    exports, win = controller()
    win.builds.built_pdf = pdf
    win.documents.file_path = tmp_path / "talk.md"
    win.builds.slide_info = [{}]                       # an older build

    exports.write_images(folder)
    _drain_idle()

    assert asked == [0]
