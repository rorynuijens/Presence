"""
The deck's logo wins, and the size slider sizes it (#23).

Theme and ratio already worked this way: a deck that names one renders it,
and the panel edits the deck.  The logo worked the other way round.  The
app's logo outranked the deck's ``logo:``, so a deck carrying its own logo
showed this machine's instead, and the panel's choice never reached the
document.  The size slider stored a number that nothing read.
"""
import base64
import re
from pathlib import Path

import pytest

from presence.slides.css import build_css
from presence.slides.frontmatter import parse_frontmatter, set_frontmatter_string
from presence.slides.themes import Theme

# A 1x1 PNG, and a second one with different pixels, so the two are told apart.
_PNG_A = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
_PNG_B = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")


def _logo_height(css: str) -> int:
    rule = re.search(r"\.slide-logo \{(.*?)\}", css, re.DOTALL).group(1)
    return int(re.search(r"height:\s*(\d+)px", rule).group(1))


# ── The stylesheet ────────────────────────────────────────────────────────────

def test_the_logo_is_drawn_at_the_slider_s_size():
    plain = build_css(Theme(), 1280, 720, "data:x")
    double = build_css(Theme(), 1280, 720, "data:x", logo_scale=2.0)
    assert _logo_height(plain) == int(720 * 0.06)
    assert _logo_height(double) == int(720 * 0.06 * 2.0)


def test_a_size_outside_the_slider_s_range_is_held_to_it():
    huge = build_css(Theme(), 1280, 720, "data:x", logo_scale=50)
    assert _logo_height(huge) == int(720 * 0.06 * 2.0)


# ── The converter ─────────────────────────────────────────────────────────────

@pytest.fixture
def converter(tmp_path, monkeypatch):
    pytest.importorskip("gi")
    import presence.converter as conv_mod
    monkeypatch.setattr(conv_mod.GLib, "get_user_cache_dir",
                        lambda: str(tmp_path / "cache"))
    app_logo = tmp_path / "app" / "app-logo.png"
    app_logo.parent.mkdir()
    app_logo.write_bytes(_PNG_A)
    deck_dir = tmp_path / "deck"
    deck_dir.mkdir()
    (deck_dir / "mark.png").write_bytes(_PNG_B)
    conv = conv_mod.Converter(logo_path=app_logo)
    return conv, deck_dir


def _logo_of(ctx) -> "bytes | None":
    if not ctx.logo_b64:
        return None
    return base64.b64decode(ctx.logo_b64.split(",", 1)[1])


def test_a_deck_that_names_a_logo_gets_its_own(converter):
    conv, deck_dir = converter
    ctx = conv._render_context({"logo": "mark.png"}, deck_dir)
    assert _logo_of(ctx) == _PNG_B


def test_an_empty_logo_key_means_none_even_with_an_app_logo(converter):
    conv, deck_dir = converter
    assert _logo_of(conv._render_context({"logo": ""}, deck_dir)) is None


def test_a_deck_that_says_nothing_gets_the_app_s_logo(converter):
    conv, deck_dir = converter
    assert _logo_of(conv._render_context({}, deck_dir)) == _PNG_A


def test_a_deck_logo_outside_its_folder_is_still_refused(converter):
    conv, deck_dir = converter
    ctx = conv._render_context({"logo": "../app/app-logo.png"}, deck_dir)
    assert _logo_of(ctx) is None


def test_moving_the_slider_is_not_answered_from_the_cache(converter):
    conv, deck_dir = converter
    before = _logo_height(conv._render_context({}, deck_dir).css)
    conv.logo_scale = 1.5
    after = _logo_height(conv._render_context({}, deck_dir).css)
    assert after == int(720 * 0.06 * 1.5) and after > before


# ── Writing the key ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("line, wanted", [
    ("logo: a.png", "assets/b.png"),
    ('logo: "a.png"', "assets/b.png"),
    ("logo: 'a.png'", ""),
    ("logo:", "assets/b.png"),     # used to become "logo:assets/b.png"
    ("logo:", ""),                 # a bare key says none already
    ("logo: a.png", ""),
])
def test_the_key_reads_back_as_what_was_written(line, wanted):
    text = f"---\ntitle: Talk\n{line}\nlang: en\n---\n# One\n"
    new = set_frontmatter_string(text, "logo", wanted) or text
    meta = parse_frontmatter(new)[0]
    assert meta == {"title": "Talk", "logo": wanted, "lang": "en"}


def test_a_deck_without_the_key_is_left_alone():
    assert set_frontmatter_string("---\ntitle: T\n---\n# One\n", "logo", "x") is None


# ── The panel and the window ──────────────────────────────────────────────────

@pytest.fixture
def window(app_factory, tmp_path):
    from presence.window import MainWindow

    def make(text: str):
        win = MainWindow(application=app_factory())
        doc = tmp_path / "talk.md"
        doc.write_text(text, encoding="utf-8")
        win.documents.file_path = doc
        win.editor.set_base_path(doc)
        win.editor.set_text(text)
        return win, doc
    return make


def test_choosing_a_logo_for_a_deck_that_names_one_edits_the_deck(window, tmp_path):
    win, doc = window("---\ntitle: Talk\nlogo: old.png\n---\n# One\n")
    picked = tmp_path / "elsewhere" / "new logo.png"
    picked.parent.mkdir()
    picked.write_bytes(_PNG_B)
    app_logo = win.converter.logo_path

    assert win.panels.on_logo(picked) is True
    meta = parse_frontmatter(win.editor.get_text())[0]
    assert meta["logo"] == "assets/new-logo.png"
    assert (doc.parent / "assets" / "new-logo.png").read_bytes() == _PNG_B
    assert win.converter.logo_path == app_logo        # the app's is untouched


def test_removing_a_deck_s_logo_writes_an_empty_key(window):
    win, _doc = window("---\nlogo: old.png\ntheme: dark\n---\n# One\n")
    assert win.panels.on_logo(None) is True
    assert parse_frontmatter(win.editor.get_text())[0] == {"logo": "", "theme": "dark"}


def test_a_deck_without_the_key_leaves_the_choice_to_the_app(window, tmp_path):
    win, _doc = window("---\ntitle: Talk\n---\n# One\n")
    before = win.editor.get_text()
    assert win.panels.on_logo(tmp_path / "x.png") is False
    assert win.editor.get_text() == before


def test_the_panel_shows_the_logo_the_deck_renders(window):
    from presence.model import parse_deck
    win, doc = window("---\nlogo: mark.png\n---\n# One\n")
    (doc.parent / "mark.png").write_bytes(_PNG_B)
    win.panels.sync_to_document(parse_deck(win.editor.get_text()))
    assert win._inspector.theme_panel._logo_row.get_subtitle() == "mark.png"

    win.editor.set_text("---\nlogo: \"\"\n---\n# One\n")
    win.panels.sync_to_document(parse_deck(win.editor.get_text()))
    assert win._inspector.theme_panel._logo_row.get_subtitle() == "None"


def test_the_panel_asks_the_document_before_touching_the_app_s_logo(gtk):
    from presence.theme_panel import ThemePanel

    class Conv:
        theme, ratio, logo_path, logo_scale = "light", "16:9", None, 1.0

    panel = ThemePanel()
    panel._converter = Conv()
    asked = []
    panel.set_document_handler(lambda *choice: asked.append(choice) or True)
    panel._set_logo(Path("/somewhere/logo.png"))
    assert asked == [("logo", Path("/somewhere/logo.png"))]
    assert panel._converter.logo_path is None
