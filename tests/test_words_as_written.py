"""What a slide or a theme says comes out as it was written (fixes #105-#107)."""

import json

import pytest

from presence.model import parse_deck
from presence.slides.html import deck_to_html
from presence.slides.renderer import render_slide_content
from presence.slides.theme_install import install_theme
from presence.slides.theme_loader import slugify


def page_of(text: str) -> str:
    return deck_to_html(parse_deck(text), "", None)[0]


# ── #105: a quote inside a callout ───────────────────────────────────────────

@pytest.mark.parametrize("offset", [None, 0])
def test_a_callout_holds_the_quote_inside_it(offset):
    page = render_slide_content(
        "> [!note]\n> Outer\n>\n> > inner\n>\n> after\n\nbelow", offset)
    box = page[page.index('<div class="callout-info"'):page.index("</div>")]
    assert all(word in box for word in ("Outer", "inner", "after"))
    assert "below" not in box
    assert page.count("<blockquote") == page.count("</blockquote>") == 1


def test_a_callout_in_a_callout_is_one_too():
    page = render_slide_content(
        "> [!tip]\n> One\n>\n> > [!danger]\n> > Two\n>\n> three\n\n> [!info]\n> Four")
    assert "blockquote" not in page and "[!" not in page
    assert page.index("callout-tip") < page.index("callout-danger") \
        < page.index("three") < page.index("callout-info")


def test_an_unknown_kind_stays_a_quote():
    page = render_slide_content("> [!what]\n> a\n>\n> > [!tip]\n> > b")
    assert "[!what]" in page and "callout-tip" in page


# ── #106: two columns and a picture ──────────────────────────────────────────

@pytest.mark.parametrize("pictures", [
    "![a](a.png)", "![a](a.png){left}", "![a](a.png){background}",
    "![a](a.png){top}", "![a](a.png)\n![b](b.png)",
])
def test_two_columns_beside_a_picture(pictures):
    page = page_of(f"# Cover\n\n---\n\n## T\n\nleft\n\n|||\n\nright\n\n{pictures}")
    assert "|||" not in page
    assert page.count('<div class="col">') == 2
    assert '<p data-src-line="10">right</p>' in page


def test_a_first_slide_with_columns_is_no_cover():
    page = page_of("# T\n\nleft\n\n|||\n\nright")
    assert "|||" not in page and "title-slide" not in page


# ── #107: names without Latin letters ────────────────────────────────────────

def test_names_without_latin_letters_get_their_own_identifier():
    names = ["北京", "東京", "Москва", "北京 2", "東京 2"]
    slugs = [slugify(name) for name in names]
    assert len(set(slugs)) == len(names)
    assert slugs == [slugify(f" {name} ") for name in names]
    assert all(slug.isascii() and slug.startswith("theme-") for slug in slugs)


@pytest.mark.parametrize("name, slug", [
    ("Zürich", "z-rich"), ("São Paulo", "s-o-paulo"), ("2077", "2077"),
    ("", "theme"), ("!!", "theme"), ("My Theme", "my-theme")])
def test_other_identifiers_stay_as_they_were(name, slug):
    assert slugify(name) == slug


def test_two_such_themes_can_both_be_installed(tmp_path):
    themes = tmp_path / "themes"
    for name in ("北京", "東京"):
        folder = tmp_path / name
        folder.mkdir()
        (folder / "theme.json").write_text(json.dumps({"name": name}))
        assert install_theme(folder, themes).name == name
    assert len(list(themes.iterdir())) == 2


def test_the_theme_editor_agrees():
    pytest.importorskip("gi")
    from presence.theme_editor.form import auto_slug
    assert auto_slug("北京") == slugify("北京")
    assert auto_slug("My -- Theme") == "my-theme"
