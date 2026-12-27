"""
Choosing and editing themes gives its memory back.

The chooser drew every theme's picture at once, each on a thread of its own:
with 29 themes that left about 200 MB and thirty font maps behind.  A closed
theme editor is never freed, so it has to let go of its picture itself.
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

    def draw(self, css, ratio, cache_file, callback):
        drawing.append(cache_file)
        most.append(len(drawing))
        time.sleep(0.02)
        cache_file.write_bytes(b"png")
        drawing.remove(cache_file)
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


def test_a_closed_editor_keeps_no_picture_and_draws_no_more(gtk, monkeypatch):
    from gi.repository import Adw, Gdk
    from presence.theme_editor import ThemeEditor, preview

    editor = ThemeEditor(Adw.Window())
    view = editor._preview
    view._picture.set_paintable(Gdk.Paintable.new_empty(16, 9))
    started = []
    monkeypatch.setattr(preview.threading, "Thread",
                        lambda **kw: started.append(kw))
    editor.emit("closed")

    assert view._picture.get_paintable() is None
    assert not view._paused.waiting
    # A drawing already on its way when the dialog closed shows nothing.
    view._render()
    view._drawn(b"png")
    assert started == []
    assert view._picture.get_paintable() is None
