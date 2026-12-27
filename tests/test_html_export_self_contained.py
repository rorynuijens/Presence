"""
Export HTML gives a page that needs nothing but itself (#24).

It used to copy the build's page, which points at the deck's pictures by path
and at a theme's fonts by file:// address, so on any other machine it opened
without them.  Each is now put in as a data URI, read through the deck's
source policy, so the export cannot carry a file the slides could not show.
"""
import base64

import pytest

from presence.slides.self_contained import self_contained
from presence.slides.sources import SourcePolicy
from tests.test_right_pdf import run_build

_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")


@pytest.fixture
def deck(tmp_path):
    pytest.importorskip("weasyprint")
    folder = tmp_path / "deck"
    (folder / "assets").mkdir(parents=True)
    (folder / "assets" / "barn.png").write_bytes(_PNG)
    theme = tmp_path / "themes" / "t" / "fonts"
    theme.mkdir(parents=True)
    (theme / "Body.woff2").write_bytes(b"wOF2 font bytes")
    secret = tmp_path / "secret.png"
    secret.write_bytes(_PNG)
    policy = SourcePolicy(folder, extra_roots=[tmp_path / "themes"])
    return folder, theme / "Body.woff2", secret, policy


def _data(kind: str, body: bytes) -> str:
    return f"data:{kind};base64,{base64.b64encode(body).decode()}"


def test_a_picture_beside_the_deck_is_put_inside_the_page(deck):
    folder, _font, _secret, policy = deck
    page, kept = self_contained('<img src="assets/barn.png" alt="a barn">',
                                policy, str(folder))
    assert page == f'<img src="{_data("image/png", _PNG)}" alt="a barn">'
    assert kept == []


def test_a_theme_font_in_the_stylesheet_is_put_inside_the_page(deck):
    folder, font, _secret, policy = deck
    page, kept = self_contained(
        f"<style>@font-face {{ src: url({font.as_uri()}) format('woff2'); }}</style>",
        policy, str(folder))
    assert "file://" not in page
    assert base64.b64encode(b"wOF2 font bytes").decode() in page
    assert kept == []


def test_a_url_in_a_style_attribute_is_put_inside_too(deck):
    folder, _font, _secret, policy = deck
    page, _kept = self_contained(
        '<div style="--p-bg: url(&quot;assets/barn.png&quot;)"></div>',
        policy, str(folder))
    assert "assets/barn.png" not in page and "data:image/png" in page


def test_a_file_the_deck_may_not_read_stays_out_and_is_reported(deck):
    folder, _font, secret, policy = deck
    html = f'<img src="{secret.as_uri()}" alt="">'
    page, kept = self_contained(html, policy, str(folder))
    assert page == html
    assert kept == [secret.as_uri()]


def test_a_missing_picture_is_reported_not_raised(deck):
    folder, _font, _secret, policy = deck
    page, kept = self_contained('<img src="assets/gone.png" alt="">',
                                policy, str(folder))
    assert kept == ["assets/gone.png"]


def test_text_about_url_on_a_slide_is_left_alone(deck):
    folder, _font, _secret, policy = deck
    html = "<pre><code>background: url(assets/barn.png);</code></pre>"
    assert self_contained(html, policy, str(folder)) == (html, [])


def test_the_same_file_is_read_once(deck, monkeypatch):
    folder, _font, _secret, policy = deck
    fetched = []
    real = policy.fetcher

    def counting():
        f = real()
        fetch = f.fetch
        f.fetch = lambda url, headers=None: (fetched.append(url), fetch(url))[1]
        return f
    monkeypatch.setattr(policy, "fetcher", counting)
    self_contained('<img src="assets/barn.png"><img src="assets/barn.png">',
                   policy, str(folder))
    assert len(fetched) == 1


def test_an_exported_deck_holds_its_picture(tmp_path, monkeypatch):
    """The whole path: build a deck with a picture, then export its page."""
    pytest.importorskip("gi")
    pytest.importorskip("weasyprint")
    import presence.converter as conv_mod
    monkeypatch.setattr(conv_mod.GLib, "get_user_cache_dir",
                        lambda: str(tmp_path / "cache"))
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "barn.png").write_bytes(_PNG)
    text = "# One\n\nWords beside it.\n\n![a barn](assets/barn.png)\n"

    conv = conv_mod.Converter()
    run_build(conv, text, tmp_path, tmp_path / "talk.pdf")
    built = conv._cache_file(".html")
    assert 'src="assets/barn.png"' in built.read_text(encoding="utf-8") or \
        str(tmp_path / "assets" / "barn.png") in built.read_text(encoding="utf-8")

    page, kept = conv.self_contained_html(built, text, tmp_path)
    assert kept == []
    assert "barn.png" not in page.split("</style>", 1)[1]
    assert _data("image/png", _PNG) in page
    conv.discard_cache_files()


def test_export_html_writes_the_self_contained_page(tmp_path, monkeypatch):
    """Export HTML itself: the file it writes holds the picture."""
    pytest.importorskip("gi")
    pytest.importorskip("weasyprint")
    import time

    from gi.repository import GLib

    import presence.converter as conv_mod
    from presence.export_controller import ExportController
    monkeypatch.setattr(conv_mod.GLib, "get_user_cache_dir",
                        lambda: str(tmp_path / "cache"))
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "barn.png").write_bytes(_PNG)
    text = "# One\n\nWords beside it.\n\n![a barn](assets/barn.png)\n"
    conv = conv_mod.Converter()
    run_build(conv, text, tmp_path, tmp_path / "talk.pdf")

    toasts, busy = [], []

    class Win:
        builds = type("B", (), {"html_uri": conv._cache_file(".html").as_uri(),
                                "built_text": text, "problems": []})()
        documents = type("D", (), {"base_dir": tmp_path})()
        converter = conv

        def export_busy(self, on):
            busy.append(on)

        def show_toast(self, message, **_how):
            toasts.append(message)

    dest = tmp_path / "out" / "talk.html"
    dest.parent.mkdir()
    ExportController(Win()).write_html(dest)
    context = GLib.MainContext.default()
    deadline = time.monotonic() + 20
    while not toasts and time.monotonic() < deadline:
        context.iteration(False)
        time.sleep(0.01)

    assert toasts == ["Exported “talk.html”"]
    assert busy == [True, False]
    assert _data("image/png", _PNG) in dest.read_text(encoding="utf-8")
    conv.discard_cache_files()
