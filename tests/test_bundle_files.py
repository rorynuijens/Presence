"""
test_bundle_files.py — A .pres file keeps everything its deck uses.

Saving a bundle used to write back slides.md, the PDF and the files sitting
directly in assets/, and nothing else.  A logo at the top of the bundle, a
custom stylesheet, or pictures in assets/photos/ were gone after the first
save.  Save as .pres from a loose .md copied assets/ and nothing else, so a
logo beside the Markdown was left behind as well.

These drive the real DocumentController against the stand-in window from
test_document_controller.py, with the real zip writing left in.
"""

import json
import zipfile
from pathlib import Path

import pytest

from presence.document_controller import DocumentController
from presence.slides import theme_loader
from tests.test_document_controller import FakeWindow

PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
       b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\x0f"
       b"\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82")

pytestmark = pytest.mark.usefixtures("pack_at_once")


class BundleWindow(FakeWindow):
    """The stand-in, plus the toast button and theme refresh bundles use."""

    def __init__(self, text: str = "") -> None:
        super().__init__(text)
        self.toast_buttons = []
        self.theme_refreshes = 0
        self.panels = self

    def show_toast(self, message, timeout=None, button=None, on_button=None):
        self.toasts.append(message)
        if button:
            self.toast_buttons.append((button, on_button))

    def refresh_themes(self):
        self.theme_refreshes += 1


@pytest.fixture
def themes_dir(tmp_path, monkeypatch):
    d = tmp_path / "data" / "themes"
    d.mkdir(parents=True)
    monkeypatch.setattr(theme_loader, "user_themes_dir", lambda: d)
    monkeypatch.setattr(theme_loader, "_flatpak_host_themes_dir", lambda: None)
    theme_loader.invalidate_theme_cache()
    yield d
    theme_loader.invalidate_theme_cache()


def opened(text: str = ""):
    win = BundleWindow(text)
    doc = DocumentController(win)
    return doc, win


def names_in(zip_path: Path) -> set[str]:
    with zipfile.ZipFile(zip_path) as zf:
        return {i.filename for i in zf.infolist() if not i.is_dir()}


def make_bundle(path: Path, entries: dict[str, bytes | str]) -> Path:
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return path


DECK = ("---\nlogo: logo.png\ncustom_css: custom.css\n---\n\n"
        "# Holiday\n\n---\n\n![the beach](assets/photos/beach.png)\n")


# ── Saving a bundle keeps every file ──────────────────────────────────────────

def test_saving_a_bundle_keeps_root_files_and_nested_assets(tmp_path, themes_dir):
    pres = make_bundle(tmp_path / "talk.pres", {
        "slides.md": DECK,
        "logo.png": PNG,
        "custom.css": "h1 { color: red; }",
        "assets/photos/beach.png": PNG,
        "assets/flat.png": PNG,
    })
    before = names_in(pres)
    doc, win = opened()
    doc.open_pres_file(pres)
    try:
        assert doc.write_document()
        after = names_in(pres)
    finally:
        doc.cleanup_pres_temp()
    assert win.errors == []
    assert before <= after


def test_save_as_bundle_takes_what_a_loose_deck_points_at(tmp_path, themes_dir):
    folder = tmp_path / "deck"
    (folder / "pics").mkdir(parents=True)
    (folder / "assets").mkdir()
    (folder / "logo.png").write_bytes(PNG)
    (folder / "pics" / "a.png").write_bytes(PNG)
    (folder / "assets" / "b.png").write_bytes(PNG)
    (folder / "unrelated.txt").write_text("not the deck's")
    text = "---\nlogo: logo.png\n---\n\n# A\n\n![a](pics/a.png)\n\n---\n\n![b](assets/b.png)\n"
    md = folder / "talk.md"
    md.write_text(text)

    doc, win = opened(text)
    doc.file_path = md
    pres = tmp_path / "out" / "talk.pres"
    pres.parent.mkdir()
    try:
        doc.setup_pres_save(pres)
        got = names_in(pres)
    finally:
        doc.cleanup_pres_temp()
    assert {"slides.md", "logo.png", "pics/a.png", "assets/b.png"} <= got
    assert "unrelated.txt" not in got


def test_save_as_markdown_takes_a_bundles_files_out_with_it(tmp_path, themes_dir):
    pres = make_bundle(tmp_path / "talk.pres", {
        "slides.md": DECK,
        "logo.png": PNG,
        "custom.css": "h1 { color: red; }",
        "assets/photos/beach.png": PNG,
    })
    doc, win = opened()
    doc.open_pres_file(pres)
    out = tmp_path / "loose"
    out.mkdir()
    doc.save_as_markdown(out / "talk.md")
    assert (out / "talk.md").read_text() == DECK
    for rel in ("logo.png", "custom.css", "assets/photos/beach.png"):
        assert (out / rel).is_file(), rel


def test_bundle_to_bundle_keeps_everything(tmp_path, themes_dir):
    pres = make_bundle(tmp_path / "talk.pres", {
        "slides.md": DECK,
        "logo.png": PNG,
        "notes/reading-list.txt": "keep me",
    })
    doc, win = opened()
    doc.open_pres_file(pres)
    copy = tmp_path / "copy.pres"
    try:
        doc.setup_pres_save(copy)
        got = names_in(copy)
    finally:
        doc.cleanup_pres_temp()
    assert {"slides.md", "logo.png", "notes/reading-list.txt"} <= got


# ── The theme travels with the deck ───────────────────────────────────────────

def install(themes_dir: Path, slug: str, name: str, accent="#0a3d62") -> Path:
    d = themes_dir / slug
    (d / "fonts").mkdir(parents=True)
    (d / "theme.json").write_text(json.dumps(
        {"name": name, "slug": slug, "accent": accent}))
    (d / "theme.css").write_text("h1 { letter-spacing: .1em; }")
    return d


def test_saving_a_bundle_carries_its_named_theme(tmp_path, themes_dir):
    install(themes_dir, "harbour", "Harbour")
    pres = make_bundle(tmp_path / "talk.pres",
                       {"slides.md": "---\ntheme: harbour\n---\n\n# Hi\n"})
    doc, win = opened()
    doc.open_pres_file(pres)
    try:
        doc.write_document()
    finally:
        doc.cleanup_pres_temp()
    got = names_in(pres)
    assert {"theme/theme.json", "theme/theme.css"} <= got


def test_a_builtin_theme_is_not_copied_and_a_stale_copy_is_dropped(
        tmp_path, themes_dir):
    pres = make_bundle(tmp_path / "talk.pres", {
        "slides.md": "---\ntheme: light\n---\n\n# Hi\n",
        "theme/theme.json": json.dumps({"name": "Old", "slug": "old"}),
    })
    doc, win = opened()
    doc.open_pres_file(pres)
    try:
        doc.write_document()
    finally:
        doc.cleanup_pres_temp()
    assert not any(n.startswith("theme/") for n in names_in(pres))


def test_a_carried_theme_not_installed_here_is_kept_on_save(tmp_path, themes_dir):
    pres = make_bundle(tmp_path / "talk.pres", {
        "slides.md": "---\ntheme: harbour\n---\n\n# Hi\n",
        "theme/theme.json": json.dumps({"name": "Harbour", "slug": "harbour"}),
    })
    doc, win = opened()
    doc.open_pres_file(pres)
    try:
        doc.write_document()
    finally:
        doc.cleanup_pres_temp()
    assert "theme/theme.json" in names_in(pres)


def test_opening_a_bundle_offers_to_install_its_theme(tmp_path, themes_dir):
    pres = make_bundle(tmp_path / "talk.pres", {
        "slides.md": "---\ntheme: harbour\n---\n\n# Hi\n",
        "theme/theme.json": json.dumps({"name": "Harbour", "slug": "harbour"}),
    })
    doc, win = opened()
    doc.open_pres_file(pres)
    try:
        assert [b for b, _ in win.toast_buttons] == ["Install"]
        assert "Harbour" in win.toasts[-1]
        win.toast_buttons[0][1]()                 # the writer clicks Install
    finally:
        doc.cleanup_pres_temp()
    assert "harbour" in theme_loader.load_all_themes()
    assert win.theme_refreshes == 1


def test_no_offer_when_the_theme_is_already_installed(tmp_path, themes_dir):
    install(themes_dir, "harbour", "Harbour")
    pres = make_bundle(tmp_path / "talk.pres", {
        "slides.md": "---\ntheme: harbour\n---\n\n# Hi\n",
        "theme/theme.json": json.dumps({"name": "Harbour", "slug": "harbour"}),
    })
    doc, win = opened()
    doc.open_pres_file(pres)
    doc.cleanup_pres_temp()
    assert win.toast_buttons == []


# ── Both engines render a deck in the theme it carries ────────────────────────

def test_a_carried_theme_is_used_when_it_is_not_installed(tmp_path, themes_dir):
    folder = tmp_path / "deck"
    (folder / "theme").mkdir(parents=True)
    (folder / "theme" / "theme.json").write_text(json.dumps(
        {"name": "Harbour", "slug": "harbour", "accent": "#0a3d62"}))
    themes = theme_loader.with_deck_theme(theme_loader.load_all_themes(), folder)
    assert themes["harbour"].accent == "#0a3d62"


def test_an_installed_theme_wins_over_the_carried_copy(tmp_path, themes_dir):
    install(themes_dir, "harbour", "Harbour", accent="#111111")
    folder = tmp_path / "deck"
    (folder / "theme").mkdir(parents=True)
    (folder / "theme" / "theme.json").write_text(json.dumps(
        {"name": "Harbour", "slug": "harbour", "accent": "#0a3d62"}))
    themes = theme_loader.with_deck_theme(theme_loader.load_all_themes(), folder)
    assert themes["harbour"].accent == "#111111"


@pytest.mark.skipif(
    __import__("importlib").util.find_spec("weasyprint") is None,
    reason="WeasyPrint is needed to produce a PDF")
def test_the_cli_renders_a_carried_theme_without_a_warning(
        tmp_path, themes_dir, caplog):
    from presence.slides.convert import convert
    folder = tmp_path / "deck"
    (folder / "theme").mkdir(parents=True)
    (folder / "theme" / "theme.json").write_text(json.dumps(
        {"name": "Harbour", "slug": "harbour", "accent": "#0a3d62"}))
    md = folder / "talk.md"
    md.write_text("---\ntheme: harbour\n---\n\n# Hi\n")
    with caplog.at_level("WARNING"):
        convert(md, folder / "talk.pdf", None, None, None, False)
    assert (folder / "talk.pdf").is_file()
    assert not [r for r in caplog.records if "not installed" in r.getMessage()]


def test_the_window_engine_renders_a_carried_theme_without_a_warning(
        tmp_path, themes_dir):
    from presence.converter import Converter
    folder = tmp_path / "deck"
    (folder / "theme").mkdir(parents=True)
    (folder / "theme" / "theme.json").write_text(json.dumps(
        {"name": "Harbour", "slug": "harbour", "accent": "#0a3d62"}))
    ctx = Converter()._render_context({"theme": "harbour"}, folder)
    assert ctx.warnings == ()
    assert "#0a3d62" in ctx.css
