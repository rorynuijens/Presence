"""
Choosing and editing themes gives its memory back.

The chooser drew every theme's picture at once, each on a thread of its own:
with 29 themes that left about 200 MB and thirty font maps behind.  The theme
editor left a web process running every time it was closed.
"""
import threading
import time

import pytest

pytest.importorskip("gi")


def test_pictures_are_drawn_one_at_a_time_and_each_is_released(
        tmp_path, monkeypatch):
    import dataclasses
    import presence.theme_manager_ui as tmu
    from presence.slides.themes import BUILTIN_THEMES

    monkeypatch.setattr("gi.repository.GLib.get_user_cache_dir",
                        lambda: str(tmp_path))
    monkeypatch.setattr(tmu.GLib, "idle_add", lambda fn, *args: fn(*args))
    events, drawing, most = [], [], []

    def draw(self, theme, css, cache_file, callback):
        drawing.append(theme.slug)
        most.append(len(drawing))
        time.sleep(0.02)
        cache_file.write_bytes(b"png")
        drawing.remove(theme.slug)
        events.append("drawn")
        callback(b"png")

    monkeypatch.setattr(tmu.ThumbCache, "_render", draw)
    monkeypatch.setattr(tmu, "release_unused",
                        lambda: events.append("released"))

    base = next(iter(BUILTIN_THEMES.values()))
    themes = [dataclasses.replace(base, slug=f"t{i}") for i in range(5)]
    cache, got = tmu.ThumbCache(), []
    # Every theme is asked for twice, as the panel and the manage page do.
    threads = [threading.Thread(target=cache._load_or_render,
                                args=(theme, "16:9", got.append))
               for theme in themes * 2]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)

    assert got == [b"png"] * 10
    assert max(most) == 1
    assert events == ["drawn", "released"] * 5


def test_closing_the_editor_ends_its_web_process(gtk, monkeypatch):
    from gi.repository import Adw
    from presence.theme_editor import ThemeEditor, preview
    if preview.WebKit is None:
        pytest.skip("WebKitGTK is not installed")

    editor = ThemeEditor(Adw.Window())
    webview, ended = editor._preview._webview, []
    # A stand-in for the call itself: no page is loaded here, so there is no
    # process yet for WebKit to report the end of.
    monkeypatch.setattr(preview.WebKit.WebView, "terminate_web_process",
                        lambda view: ended.append(view))
    editor.emit("closed")

    assert ended == [webview]
    assert webview.get_parent() is None
    assert editor._preview._webview is None
    # A preview already on its way when the dialog closed does nothing.
    editor._preview._render()
    editor.emit("closed")
    assert ended == [webview]
