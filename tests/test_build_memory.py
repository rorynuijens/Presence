"""
A finished build gives its memory back.

Freed is not returned: WeasyPrint's box tree waits for the cycle collector,
and glibc keeps the pages after that.  Forty rebuilds of one small deck left
the window at about 530 MB, and at about 295 MB with the release in place.
"""
import threading
import weakref
from types import SimpleNamespace

import pytest

from presence import memory
from tests.in_process import InProcess


def test_release_collects_before_it_trims(monkeypatch):
    calls = []
    monkeypatch.setattr(memory.gc, "collect", lambda: calls.append("collect"))
    monkeypatch.setattr(memory, "_malloc_trim",
                        lambda pad: calls.append(("trim", pad)))
    memory.release_unused()
    assert calls == ["collect", ("trim", 0)]


def test_release_without_malloc_trim(monkeypatch):
    # musl and macOS have no such function.
    monkeypatch.setattr(memory, "_malloc_trim", None)
    memory.release_unused()


@pytest.mark.parametrize("deck, signal", [
    ("# One\n\nWords.\n", "conversion-complete"),
    ("", "conversion-failed"),
])
def test_a_build_releases_once_its_document_is_let_go(
        tmp_path, monkeypatch, deck, signal):
    pytest.importorskip("gi")
    pytest.importorskip("weasyprint")
    import presence.converter as converter
    from presence.slides import build
    from gi.repository import GLib

    monkeypatch.setattr(converter.GLib, "get_user_cache_dir",
                        lambda: str(tmp_path / "cache"))
    documents, left_alive, threads = [], [], []
    released = threading.Event()

    lay_out = build._lay_out

    def recording_lay_out(*args):
        result = lay_out(*args)
        documents.append(weakref.ref(result))
        return result

    def recording_release():
        memory.release_unused()
        left_alive.extend(ref for ref in documents if ref() is not None)
        threads.append(threading.current_thread())
        released.set()

    monkeypatch.setattr(build, "_lay_out", recording_lay_out)
    monkeypatch.setattr(converter, "Worker", InProcess)
    monkeypatch.setattr(converter, "release_unused", recording_release)

    conv, loop, said = converter.Converter(theme="light"), GLib.MainLoop(), []
    for name in ("conversion-complete", "conversion-failed"):
        conv.connect(name, lambda *_, name=name: (said.append(name), loop.quit()))
    conv.convert(deck, tmp_path, tmp_path / "talk.pdf")
    GLib.timeout_add_seconds(60, loop.quit)
    loop.run()

    assert said == [signal]
    assert released.wait(10)
    assert len(documents) == (signal == "conversion-complete")
    assert left_alive == [], "released while the build still held its document"
    assert threads != [threading.main_thread()]
    conv.discard_cache_files()


@pytest.mark.parametrize("deck, fails", [
    ("# One\n\nWords.\n", False),
    ("", True),
])
def test_the_one_page_per_slide_export_releases_too(tmp_path, monkeypatch,
                                                    deck, fails):
    # It lays the whole deck out again on its own thread, so it leaves as
    # much behind as a build does.
    pytest.importorskip("gi")
    pytest.importorskip("weasyprint")
    import presence.converter as converter_module
    from presence.slides import build
    import presence.export_controller as export_controller
    from gi.repository import GLib

    monkeypatch.setattr(converter_module.GLib, "get_user_cache_dir",
                        lambda: str(tmp_path / "cache"))
    documents, left_alive, threads = [], [], []
    released = threading.Event()

    lay_out = build._lay_out

    def recording_lay_out(*args):
        result = lay_out(*args)
        documents.append(weakref.ref(result))
        return result

    def recording_release():
        memory.release_unused()
        left_alive.extend(ref for ref in documents if ref() is not None)
        threads.append(threading.current_thread())
        released.set()

    monkeypatch.setattr(build, "_lay_out", recording_lay_out)
    monkeypatch.setattr(converter_module, "Worker", InProcess)
    monkeypatch.setattr(export_controller, "release_unused", recording_release)

    loop, toasts = GLib.MainLoop(), []

    class Win:
        editor    = SimpleNamespace(get_text=lambda: deck)
        documents = SimpleNamespace(base_dir=tmp_path)
        converter = converter_module.Converter(theme="light")

        def export_busy(self, _busy): pass

        def show_toast(self, message, **_how):
            toasts.append(message)
            loop.quit()

    dest = tmp_path / "slides.pdf"

    export_controller.ExportController(Win()).write_slides_pdf(dest)
    timeout = GLib.timeout_add_seconds(60, loop.quit)
    loop.run()
    GLib.source_remove(timeout)

    assert len(toasts) == 1
    assert ("Could not export" in toasts[0]) == fails
    assert dest.exists() != fails
    assert released.wait(10)
    assert left_alive == [], "released while the export still held its document"
    assert threads and threads[0] is not threading.main_thread()
