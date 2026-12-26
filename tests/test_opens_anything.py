"""
test_opens_anything.py — 1.13: a deck, a settings block or a settings file
that is not quite right.

*  A file is saved the way it was stored: its encoding, its mark and its line
   endings (#34).
*  No settings block raises, or grows into something the file is not (#35),
   and one that cannot be read names its line (I4).
*  The window and the CLI work out the same theme, ratio, logo and
   stylesheet, and say the same when they cannot (I6).
*  One damaged setting of the app costs that setting only (#36).
*  Nothing scrolls the strip while the cursor rests (I5).
"""
import json
import logging

import pytest

from presence.model import parse_deck
from presence.slides.convert import convert
from presence.slides.diagnostics import build_warnings
from presence.slides.files import NotTextError, read_text
from presence.slides.frontmatter import parse_frontmatter, settings_problem
from presence.slides.render_context import AppDefaults, RenderContexts


# ── #34: text, exactly ────────────────────────────────────────────────────────

@pytest.mark.parametrize("raw", [
    "# Café\n\nTwee\n".encode(),
    b"\xef\xbb\xbf" + "---\ntheme: dark\n---\n# Café\n".encode(),
    "# Één\r\n\r\nTwee\r\n".encode(),
    b"# Old\rMac\r",
    b"\xff\xfe" + "# Café\r\n".encode("utf-16-le"),
    b"\xfe\xff" + "# Café\n".encode("utf-16-be"),
    b"# caf\xe9 \x80 5\r\n",
    b"no line ending",
    b"",
])
def test_a_text_is_written_back_byte_for_byte(tmp_path, raw):
    path = tmp_path / "talk.md"
    path.write_bytes(raw)
    text, stored = read_text(path)
    assert "\r" not in text and "\ufeff" not in text
    assert stored.encode(text) == raw


def test_a_byte_order_mark_does_not_hide_the_settings(tmp_path):
    path = tmp_path / "talk.md"
    path.write_bytes(b"\xef\xbb\xbf---\ntheme: dark\n---\n# Hi\n")
    assert parse_deck(read_text(path)[0]).meta == {"theme": "dark"}


@pytest.mark.parametrize("raw", [b"\x89PNG\r\n\x1a\n\0\0", b"a\0b", b"\x81\x8d",
                                 b"\xff\xfea"])
def test_what_is_not_text_is_refused(tmp_path, raw):
    path = tmp_path / "talk.md"
    path.write_bytes(raw)
    with pytest.raises(NotTextError):
        read_text(path)


def test_a_letter_the_old_encoding_lacks_makes_it_utf_8(tmp_path):
    path = tmp_path / "talk.md"
    path.write_bytes(b"caf\xe9\r\n")
    text, stored = read_text(path)
    assert stored.guessed
    text += "→\n"
    assert stored.fitting(text).encode(text) == "café\r\n→\r\n".encode()


def _controller():
    pytest.importorskip("gi")
    from tests.test_document_controller import FakeWindow
    from presence.document_controller import DocumentController
    win = FakeWindow()
    return DocumentController(win), win


def test_opening_and_saving_keeps_windows_line_endings(tmp_path):
    doc, win = _controller()
    path = tmp_path / "talk.md"
    path.write_bytes(b"\xef\xbb\xbf# One\r\n\r\nTwo\r\n")
    doc.load_into_editor(path)
    doc.shut_down()
    assert win.editor.get_text() == "# One\n\nTwo\n"

    win.editor.set_text("# One\n\nThree\n")
    assert doc.write_document()
    assert path.read_bytes() == b"\xef\xbb\xbf# One\r\n\r\nThree\r\n"


def test_a_file_that_is_not_unicode_opens_and_says_so(tmp_path):
    doc, win = _controller()
    path = tmp_path / "talk.md"
    path.write_bytes(b"# caf\xe9\n")
    doc.load_into_editor(path)
    doc.shut_down()
    assert win.editor.get_text() == "# café\n"
    assert "Western European" in win.toasts[0]


def test_the_cli_opens_it_and_says_the_same(tmp_path, caplog):
    path = tmp_path / "talk.md"
    path.write_bytes(b"# caf\xe9\r\n")
    with caplog.at_level(logging.WARNING):
        convert(path, tmp_path / "talk.pdf", None, None, None, False)
    assert "Western European" in caplog.text


# ── #35: settings from anyone ─────────────────────────────────────────────────

def _laughs(levels: int) -> str:
    lines = ["a0: &a0 [x, x, x, x, x, x, x, x, x, x]"]
    for n in range(1, levels):
        lines.append(f"a{n}: &a{n} [" + ", ".join([f"*a{n - 1}"] * 10) + "]")
    return "\n".join([*lines, f"title: *a{levels - 1}"])


@pytest.mark.parametrize("block, meta", [
    ("date: 2026-02-30", {"date": "2026-02-30"}),
    ("date: 2026-02", {"date": "2026-02"}),
    ("date: 2026-02-03", {"date": "2026-02-03"}),
    ("date: 2001-01-01 00:00:00 +99:99", {"date": "2001-01-01 00:00:00 +99:99"}),
    ("ratio: [16, 9]", {"ratio": "16, 9"}),
    ("ratio: {a: b}", {"ratio": "{'a': 'b'}"}),
    ("ratio: 16:9", {"ratio": "16:9"}),
    ("ratio: 21:9", {"ratio": "21:9"}),
    ("title: 1.10", {"title": "1.10"}),
    ("theme:", {"theme": ""}),
    ("remote_images: true", {"remote_images": True}),
    ("title: &t Talk\nfooter: *t", {"title": "Talk", "footer": "Talk"}),
    ("theme: " + "9" * 5000, {"theme": "9" * 5000}),
])
def test_a_setting_reads_as_it_was_typed(block, meta):
    assert parse_frontmatter(f"---\n{block}\n---\n# Hi\n") == (meta, "# Hi\n")


@pytest.mark.parametrize("block", [
    _laughs(6),
    "title: &a [*a]",
    "title: " + "[" * 3000 + "]" * 3000,
    "title: " + "{a: " * 100 + "}" * 100,
    "theme: !!bool x",
    "theme: !!python/object:os.system x",
])
def test_a_block_that_cannot_be_trusted_stays_text(block):
    text = f"---\n{block}\n---\n# Hi\n"
    assert parse_frontmatter(text) == ({}, text)
    assert settings_problem(text) is not None


def test_every_step_of_typing_a_settings_block_can_be_read():
    text = ('---\ntitle: "A: b"\ndate: 2026-02-30\nratio: [16, 9]\n'
            "footer: 'x'\nlang: {a: !!int b}\n---\n# Hi\n")
    for end in range(len(text) + 1):
        parse_deck(text[:end] + "\n---\n# Hi\n")


# ── I4: which line ────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text, line, says", [
    ("---\ntitle: a: b\ntheme: dark\n---\n# Hi\n", 2, "title: a: b"),
    ("\n\n---\ntheme: dark\ntitle: a: b\n---\n# Hi\n", 5, "title: a: b"),
    ("---\n\n# mine\ntheme: dark\n\ttitle: x\n---\n# Hi\n", 5, "title: x"),
    ('---\ntheme: dark\ntitle: "a\nlang: nl\n---\n# Hi\n', 3, 'title: "a'),
    ("---\ntheme: [dark\nlang: nl\n---\n# Hi\n", 2, "theme: [dark"),
    ("---\ntheme: dark\nlang\ntitle: x\n---\n# Hi\n", 3, "lang"),
    ("---\ntheme: @dark\n---\n# Hi\n", 2, "theme: @dark"),
])
def test_the_line_that_is_wrong_is_named(text, line, says):
    problem = parse_deck(text).settings_problem
    assert (problem.line, problem.text) == (line, says)
    said = build_warnings([], problem=problem)
    assert len(said) == 1 and f"line {line} ({says})." in said[0]


@pytest.mark.parametrize("text, hint", [
    ("---\ntitle: a: b\n---\n", "quotes"),
    ("---\na: b\n\ttitle: x\n---\n", "spaces"),
])
def test_it_says_what_to_do_when_that_is_known(text, hint):
    assert hint in build_warnings([], problem=settings_problem(text))[0]


@pytest.mark.parametrize("text", [
    "---\n# Slide one\n---\n\n# Two\n",
    "---\nJust [some words\n---\n# Two\n",
    "---\n- one: [\n---\n# Two\n",
    "---\ntheme: dark\n---\n# Hi\n",
    "# Hi\n\n---\ntitle: a: b\n---\n",
    "",
])
def test_a_deck_without_a_broken_block_has_no_problem(text):
    assert parse_deck(text).settings_problem is None


# ── I6: one set of settings ───────────────────────────────────────────────────

BAD = ("---\ntheme: nowhere\nratio: 21:9\nlogo: gone.png\n"
       "custom_css: gone.css\n---\n# Hi\n")


def test_the_window_and_the_cli_say_the_same(tmp_path, caplog):
    path = tmp_path / "talk.md"
    path.write_text(BAD)
    window = RenderContexts().resolve(parse_deck(BAD).meta, tmp_path, AppDefaults())
    assert [w.split()[0] for w in window.warnings] == [
        "Theme", "Ratio", "Stylesheet", "Logo"]
    assert "'21:9'" in window.warnings[1] and "16:9." in window.warnings[1]
    assert (window.width, window.height) == (1280, 720)

    with caplog.at_level(logging.WARNING):
        convert(path, tmp_path / "talk.pdf", None, None, None, False)
    said = [r.getMessage() for r in caplog.records if "convert" in r.name]
    assert said == list(window.warnings)


def test_a_deck_with_everything_in_order_says_nothing(tmp_path):
    from PIL import Image
    Image.new("RGB", (4, 4)).save(tmp_path / "logo.png")
    (tmp_path / "x.css").write_text(".slide { --mine: 1; }")
    look = RenderContexts().resolve(
        {"theme": "dark", "ratio": "4:3", "logo": "logo.png",
         "custom_css": "x.css"}, tmp_path, AppDefaults())
    assert look.warnings == () and look.logo_b64 and "--mine" in look.css


def test_a_warning_comes_with_the_remembered_answer_too(tmp_path):
    contexts = RenderContexts()
    meta = {"logo": "gone.png"}
    first = contexts.resolve(meta, tmp_path, AppDefaults())
    assert contexts.resolve(meta, tmp_path, AppDefaults()) is first
    other = contexts.resolve({"logo": "lost.png"}, tmp_path, AppDefaults())
    assert "lost.png" in other.warnings[0]


def test_an_empty_theme_or_ratio_is_the_apps(tmp_path):
    meta = parse_deck("---\ntheme:\nratio:\n---\n# Hi\n").meta
    look = RenderContexts().resolve(meta, tmp_path, AppDefaults("dark", "4:3"))
    assert (look.theme.slug, look.width, look.warnings) == ("dark", 1024, ())


# ── #36: the app's own settings ───────────────────────────────────────────────

@pytest.fixture
def settings_file():
    pytest.importorskip("gi")
    from presence import session
    return session._session_file()


@pytest.mark.parametrize("content", [
    b"[]", b"3", b"null", b"", b"{", b"\xff\xfe\0", b"[" * 100_000,
])
def test_a_damaged_settings_file_reads_as_none(settings_file, content):
    from presence import session
    settings_file.write_bytes(content)
    assert session.load_window_state()["width"] == 1400
    assert session.load_editor_prefs()["theme"] == "light"
    assert session.load_presentation_prefs()["speaking_rate"] == 110
    assert session.load_recent_files() == []
    session.save_window_state({"width": 900})
    session.save_recent_file(settings_file)
    assert session.load_window_state()["width"] == 900
    assert session.load_recent_files() == [str(settings_file.resolve())]


@pytest.mark.parametrize("bad", ["x", None, [], {}, True, 10 ** 40, float("inf"),
                                 float("nan")])
def test_one_bad_value_does_not_reset_the_rest(settings_file, bad):
    from presence import session
    settings_file.write_text(json.dumps({
        "window_width": bad, "window_height": 700, "editor_font_size": bad,
        "editor_logo_scale": bad, "editor_theme": "dark", "pres_timer_minutes": bad,
        "pres_speaking_rate": 90, "recent_files": bad}))
    state, prefs = session.load_window_state(), session.load_editor_prefs()
    assert (state["width"], state["height"]) == (1400, 700)
    assert (prefs["font_size"], prefs["logo_scale"], prefs["theme"]) == (13, 1.0, "dark")
    talk = session.load_presentation_prefs()
    assert (talk["timer_minutes"], talk["speaking_rate"]) == (0, 90)
    assert session.load_recent_files() == []


def test_a_damaged_list_of_recent_files_keeps_what_is_good(settings_file, tmp_path):
    from presence import session
    good = tmp_path / "good.md"
    good.write_text("x")
    settings_file.write_text(json.dumps(
        {"recent_files": [3, None, "/a\0b", "/" + "x" * 5000, str(good)]}))
    assert session.load_recent_files() == [str(good)]


def test_the_window_opens_on_a_damaged_settings_file(settings_file, app_factory):
    from presence.window import MainWindow
    settings_file.write_text(json.dumps(
        {"window_width": 10 ** 12, "editor_theme": 7, "editor_ratio": "x",
         "editor_logo_scale": "big", "window_thumb_size": []}))
    assert MainWindow(application=app_factory()).converter.theme == "light"


# ── I5: the strip stays put ───────────────────────────────────────────────────

SLIDES = "# One\n\nfirst\n\n---\n\n# Two\n\nsecond\n"


@pytest.fixture
def clock():
    pytest.importorskip("gi")
    from tests.test_settle_clock import FakeWindow, QuickClock
    win = FakeWindow(SLIDES)
    c = QuickClock(win)
    c.start()
    c.document_replaced(SLIDES, slide=0)
    yield c, win
    c.stop()


def test_the_strip_is_left_alone_while_the_cursor_rests(clock):
    from tests.test_settle_clock import _spin
    c, win = clock
    _spin(c.CURSOR_MS * 3)
    win.sidebar.scrolled.clear()
    _spin(c.CURSOR_MS * 8)
    assert win.sidebar.scrolled == []
    assert c._cursor_source is None

    win.editor.offset = SLIDES.index("# Two")
    c.on_cursor_moved(win.editor)
    for _ in range(100):                # a busy machine may stall for a while
        if c.current_slide == 1:
            break
        _spin(c.CURSOR_MS)
    assert c.current_slide == 1 and win.sidebar.scrolled[-1] == 1


def test_a_closed_window_follows_nothing(clock):
    c, win = clock
    c.stop()
    c.on_cursor_moved(win.editor)
    c.refresh()
    assert c._cursor_source is None


def test_every_way_the_cursor_moves_is_reported(gtk):
    from presence.editor import Editor
    editor = Editor()
    moves = []
    editor.connect("cursor-moved", lambda _e: moves.append(1))
    for act in (lambda: editor.set_text(SLIDES),
                lambda: editor.place_cursor_at_offset(20),
                lambda: editor.set_text_as_user_action("# Other"),
                lambda: editor.apply_edit(0, 1, "##", 2),
                lambda: editor.undo()):
        moves.clear()
        act()
        assert moves, act


def test_the_strip_scrolls_to_the_cursors_slide(gtk):
    """It never did: the list's parent is a viewport, not the scroller."""
    from presence.sidebar import Sidebar
    strip = Sidebar()
    strip.update_from_deck(parse_deck("\n---\n\n".join(["# A\n"] * 20)))
    width = strip.measure(gtk.Orientation.HORIZONTAL, -1).natural
    strip.allocate(width, 700, -1, None)
    scroll = strip._list.get_ancestor(gtk.ScrolledWindow).get_vadjustment()
    row = strip._rows[15]
    strip._scroll_row_into_view(row)
    top = row.compute_bounds(strip._list)[1].get_y()
    assert scroll.get_value() <= top < scroll.get_value() + scroll.get_page_size()
    assert scroll.get_value() > 0


def test_a_document_opens_with_the_cursor_on_its_first_slide(gtk):
    from presence.editor import Editor
    editor = Editor()
    editor.set_text(SLIDES)
    assert editor.get_cursor_offset() == 0


def test_the_strip_keeps_a_selection_when_its_row_comes_back(gtk):
    from presence.sidebar import Sidebar
    strip = Sidebar()
    strip.update_from_deck(parse_deck(SLIDES))
    strip.scroll_to_index(1)
    strip.update_from_deck(parse_deck("# One\n"))
    strip.update_from_deck(parse_deck(SLIDES))
    assert strip.selected_index() == 1
