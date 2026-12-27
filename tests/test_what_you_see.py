"""
test_what_you_see.py — The deck on screen, in the talk and on paper agree.

*  "Up to date" counts the pictures, theme, logo and stylesheet a build was
   made from, not only its words.
*  A picture that is not whole is named, by the window and the command line.
*  Everything that waits for a build runs when it lands.
*  The logo slider builds once, when it rests.
*  The strip keeps only the pictures near the view ready to draw.
"""

import io
import logging
import os
from types import SimpleNamespace

import pytest
from PIL import Image

from presence.slides.utils import picture_damaged
from tests.test_right_pdf import _coordinator, run_build


def _picture(kind="PNG", size=(400, 300), **how) -> bytes:
    out = io.BytesIO()
    Image.effect_noise(size, 60).convert("RGB").save(out, kind, **how)
    return out.getvalue()


# ── Whether a build still holds ──────────────────────────────────────────────

THEME = '{"name": "Mine", "slug": "mine", "bg": "#ffffff"}'


@pytest.fixture
def built(tmp_path, monkeypatch):
    """A converter that has just built a deck using one file of each kind."""
    pytest.importorskip("gi")
    pytest.importorskip("weasyprint")
    from presence import converter as mod
    from presence.slides import theme_loader
    from presence.slides.theme_loader import invalidate_theme_cache
    monkeypatch.setattr(theme_loader, "user_themes_dir",
                        lambda: tmp_path / "themes")
    monkeypatch.setattr(mod.GLib, "get_user_cache_dir",
                        lambda: str(tmp_path / "cache"))
    monkeypatch.setattr(mod.GLib, "idle_add", lambda fn, *args: fn(*args))
    invalidate_theme_cache()
    theme = tmp_path / "themes" / "mine"
    theme.mkdir(parents=True)
    (theme / "theme.json").write_text(THEME)
    (theme / "theme.css").write_text(".slide { color: navy; }")

    deck = tmp_path / "deck"
    deck.mkdir()
    (deck / "a.png").write_bytes(_picture())
    (deck / "logo.png").write_bytes(_picture(size=(40, 40)))
    (deck / "own.css").write_text("h1 { color: red; }")
    conv = mod.Converter()
    failed = []
    conv.connect("conversion-failed", lambda _c, message: failed.append(message))
    run_build(conv, "---\ntheme: mine\nlogo: logo.png\ncustom_css: own.css\n---\n"
                    "# One\n\n---\n\n## Two\n\n![a](a.png)\n\n---\n\n"
                    "## Three\n\n![b](later.png)\n",
              deck, tmp_path / "talk.pdf")
    assert failed == []
    yield SimpleNamespace(conv=conv, deck=deck, theme=theme)
    invalidate_theme_cache()


def test_a_build_holds_while_nothing_it_was_made_from_changes(built):
    assert built.conv.built_from_what_is_there(built.deck)


@pytest.mark.parametrize("name", ["a.png", "logo.png", "own.css"])
def test_a_file_changed_on_disk_makes_the_build_out_of_date(built, name):
    path = built.deck / name
    path.write_bytes(path.read_bytes() + b"\n")
    assert not built.conv.built_from_what_is_there(built.deck)


def test_a_file_put_back_as_it_was_makes_it_right_again(built):
    path = built.deck / "a.png"
    was, body = path.stat(), path.read_bytes()
    path.unlink()
    assert not built.conv.built_from_what_is_there(built.deck)
    path.write_bytes(body)
    os.utime(path, ns=(was.st_atime_ns, was.st_mtime_ns))
    assert built.conv.built_from_what_is_there(built.deck)


def test_a_missing_picture_that_turns_up_counts(built):
    (built.deck / "later.png").write_bytes(_picture())
    assert not built.conv.built_from_what_is_there(built.deck)


def test_a_theme_edited_on_disk_counts(built):
    (built.theme / "theme.css").write_text(".slide { color: darkgreen; }")
    assert not built.conv.built_from_what_is_there(built.deck)


def test_the_logo_size_and_the_folder_count(built, tmp_path):
    assert not built.conv.built_from_what_is_there(tmp_path)
    built.conv.logo_scale = 1.5
    assert not built.conv.built_from_what_is_there(built.deck)


def test_an_export_builds_again_when_a_picture_changed(tmp_path):
    from presence.build_file import write_build
    coord, win = _coordinator(tmp_path)
    coord.trigger()
    win.converter.finish()
    coord.built_pdf = write_build(b"%PDF", tmp_path / "talk.pdf", None)
    ran = []
    coord.with_current_build(lambda: ran.append("as it is"))
    assert ran == ["as it is"] and coord.state() == "current"

    win.converter.built_from_what_is_there = lambda _base_dir: False
    assert coord.state() == "stale"
    coord.with_current_build(lambda: ran.append("built again"))
    assert ran == ["as it is"] and win.converter.running
    win.converter.finish()
    assert ran == ["as it is", "built again"]


# ── What waits for a build ───────────────────────────────────────────────────

def test_everything_that_waits_for_a_build_runs(tmp_path):
    """Present used to take the place of an export that was still waiting."""
    coord, win = _coordinator(tmp_path)
    ran = []
    coord.with_current_build(lambda: ran.append("export"))
    coord.with_current_build(lambda: ran.append("present"))
    assert win.converter.queued is None          # and one build serves both
    win.converter.finish()
    assert ran == ["export", "present"]


def test_present_asked_twice_opens_one_talk():
    pytest.importorskip("gi")
    from presence.talk_controller import TalkController
    waiting = []
    busy = SimpleNamespace(busy=False)

    def with_current_build(action, on_wait):
        waiting.append(action)
        on_wait.busy = True
    talk = TalkController(SimpleNamespace(
        present_busy=busy,
        builds=SimpleNamespace(with_current_build=with_current_build)))
    talk.present()
    talk.present()
    talk.rehearse()
    assert len(waiting) == 1


# ── The logo slider ──────────────────────────────────────────────────────────

def test_the_logo_slider_builds_once_it_rests(monkeypatch):
    pytest.importorskip("gi")
    from presence import handlers
    from presence import panel_controller as mod
    done, timers = [], {}

    def timeout_add(_ms, fn):
        timers[len(done) + 1] = fn
        return len(done) + 1
    monkeypatch.setattr(handlers.GLib, "timeout_add", timeout_add)
    monkeypatch.setattr(handlers.GLib, "source_remove", timers.pop)
    panels = mod.PanelController(SimpleNamespace(
        clock=SimpleNamespace(refresh=lambda: done.append("preview")),
        builds=SimpleNamespace(update_chip=lambda: None,
                               build_if_needed=lambda: done.append("build"))))
    for _step in range(5):
        panels._on_logo_size_changed(None)
    assert done == ["preview"] * 5 and len(timers) == 1

    next(iter(timers.values()))()
    assert done == ["preview"] * 5 + ["build"]
    panels.stop()                               # nothing left to remove


def test_a_resting_slider_does_not_build_what_is_being_built(tmp_path):
    coord, win = _coordinator(tmp_path)
    coord.build_if_needed()
    coord.build_if_needed()
    assert win.converter.running and win.converter.queued is None
    win.converter.settings = ("another size",)
    coord.build_if_needed()
    assert win.converter.queued is not None


# ── Damaged pictures ─────────────────────────────────────────────────────────

def _damaged_files():
    png, jpeg = _picture(), _picture("JPEG")
    half = len(png) // 2
    # A camera's preview in the head ends with the same mark as the picture.
    head = b"\xff\xe1" + (len(jpeg[:9000]) + 4).to_bytes(2, "big")
    with_preview = jpeg[:2] + head + jpeg[:9000] + b"\xff\xd9" + jpeg[2:]
    return {
        "cut.png": png[:half],
        "flipped.png": png[:half] + bytes(200) + png[half + 200:],
        "cut.jpg": jpeg[:len(jpeg) // 2],
        "preview.jpg": with_preview[:len(with_preview) - len(jpeg) // 2],
        "words.png": b"not a picture",
        "empty.png": b"",
        "broken.svg": b"<svg",
    }


def _whole_files():
    return {
        "a.png": _picture(), "a.jpg": _picture("JPEG"),
        "progressive.jpg": _picture("JPEG", progressive=True),
        "trailing.jpg": _picture("JPEG") + b"added by a phone",
        "a.webp": _picture("WEBP"), "a.gif": _picture("GIF"),
        "a.svg": b'<svg xmlns="http://www.w3.org/2000/svg" width="9" height="9"/>',
    }


def _cli_says(tmp_path, caplog, files) -> str:
    pytest.importorskip("weasyprint")
    from presence.slides.convert import convert
    for name, body in files.items():
        (tmp_path / name).write_bytes(body)
    deck = tmp_path / "talk.md"
    deck.write_text("# Talk\n\n---\n\n" + "\n\n---\n\n".join(
        f"## {name}\n\n![it]({name})" for name in files))
    with caplog.at_level(logging.WARNING, "presence"):
        convert(deck, tmp_path / "talk.pdf", None, None, None, False)
    return "\n".join(r.getMessage() for r in caplog.records
                     if r.name.startswith("presence"))


def test_a_damaged_picture_is_named_with_its_slide(tmp_path, caplog):
    files = _damaged_files()
    said = _cli_says(tmp_path, caplog, files)
    assert said == ("Pictures are damaged, or not pictures: cut.png (slide 2), "
                    "flipped.png (slide 3), cut.jpg (slide 4), "
                    "preview.jpg (slide 5) and 3 more.")
    for name in ("words.png", "empty.png", "broken.svg"):   # the 3 more
        caplog.clear()
        assert name in _cli_says(tmp_path, caplog, {name: files[name]})


def test_a_whole_picture_is_not_called_damaged(tmp_path, caplog):
    assert _cli_says(tmp_path, caplog, _whole_files()) == ""


def test_a_file_is_read_through_once_until_it_changes(tmp_path, monkeypatch):
    from presence.slides import utils
    path = tmp_path / "a.png"
    path.write_bytes(_picture())
    opened = []
    real = utils.open_picture
    monkeypatch.setattr(utils, "open_picture",
                        lambda file: opened.append(file) or real(file))
    assert not picture_damaged(path, path.stat())
    assert not picture_damaged(path, path.stat())
    assert len(opened) == 1


def test_the_window_says_what_the_command_line_says(built):
    (built.deck / "a.png").write_bytes(_picture()[:20_000])
    run_build(built.conv, "# One\n\n---\n\n## Two\n\n![a](a.png)\n",
              built.deck, built.deck / "talk.pdf")
    said = [p.text for p in built.conv.problems]
    assert len(said) == 1 and "a.png" in said[0] and "damaged" in said[0]


# ── The strip ────────────────────────────────────────────────────────────────

def test_the_strip_holds_only_the_pictures_near_the_view(gtk):
    from gi.repository import Gdk, GLib
    from presence.model import parse_deck
    from presence.sidebar import Sidebar
    count = 60
    deck = parse_deck("\n\n---\n\n".join(f"## S{i}" for i in range(count)))
    png = _picture(size=(160, 90))
    bar = Sidebar()
    bar.update_from_conversion([{} for _ in range(count)], [png] * count, deck)

    def settle():
        place = Gdk.Rectangle()
        place.width, place.height = 300, 700
        bar.measure(gtk.Orientation.HORIZONTAL, -1)
        bar.measure(gtk.Orientation.VERTICAL, 300)
        bar.size_allocate(place, -1)
        while GLib.MainContext.default().iteration(False):
            pass

    def ready():
        return [i for i, row in enumerate(bar._rows)
                if row._picture.get_paintable() is not None]
    settle()
    first = ready()
    assert first and first[0] == 0 and len(first) < count / 2

    view = bar._scroller.get_vadjustment()
    view.set_value(view.get_upper())
    last = ready()
    assert last[-1] == count - 1 and 0 not in last and len(last) < count / 2
    # A row that let go of its picture still has it to give.
    assert all(row.get_thumbnail() for row in bar._rows)
