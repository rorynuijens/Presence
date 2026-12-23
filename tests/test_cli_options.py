"""
test_cli_options.py — What presence-cli is told outranks the deck (#21a, #21b).

``--theme`` and ``--ratio`` defaulted to ``light`` and ``16:9``, and the
frontmatter replaced them only when they still had those values.  So the
help's "overridden by frontmatter" was true of every theme but one: asking
for ``--theme light`` on a deck that named ``dark`` gave the dark deck,
and asking for any other theme gave that theme.  Now an option that is not
given is None, the deck decides, and one that is given wins.

``--install-theme`` printed the source's file name under the themes folder
as the place it went, which for a zip is a folder called ``theme.zip``.
"""

import re
import json
import sys
import zipfile

import pytest

from presence.slides import theme_install, theme_loader

pytestmark = pytest.mark.skipif(
    __import__("importlib").util.find_spec("weasyprint") is None,
    reason="WeasyPrint is not installed",
)

from presence.slides.themes import ASPECT_RATIOS  # noqa: E402

FOUR_THREE, SIXTEEN_NINE = ASPECT_RATIOS["4:3"], ASPECT_RATIOS["16:9"]

DECK = "---\ntheme: dark\nratio: \"4:3\"\n---\n\n# Hello\n"


def _run(*argv: str) -> None:
    from presence.slides.cli import main
    old, sys.argv = sys.argv, ["presence-cli", *argv]
    try:
        main()
    finally:
        sys.argv = old


@pytest.fixture
def seen(monkeypatch):
    """What convert() was asked to build with, after the frontmatter."""
    import importlib
    # The package exports the function under the module's name.
    convert_mod = importlib.import_module("presence.slides.convert")
    asked = []
    real = convert_mod.deck_to_html

    def spy(deck, css, logo_b64, *, width, height, **kw):
        background = re.search(r"--p-bg:\s*(.*?);", css)[1]
        asked.append(((width, height), background))
        return real(deck, css, logo_b64, width=width, height=height, **kw)

    monkeypatch.setattr(convert_mod, "deck_to_html", spy)
    return asked


def _bg(slug):
    from presence.slides.themes import BUILTIN_THEMES
    return BUILTIN_THEMES[slug].bg


@pytest.mark.parametrize("argv, size, theme", [
    ((), FOUR_THREE, "dark"),                            # the deck decides
    (("--theme", "light"), FOUR_THREE, "light"),         # was ignored
    (("--theme", "dark"), FOUR_THREE, "dark"),
    (("--ratio", "16:9"), SIXTEEN_NINE, "dark"),           # was ignored
    (("--theme", "light", "--ratio", "16:9"), SIXTEEN_NINE, "light"),
])
def test_an_option_given_wins_and_one_not_given_leaves_it_to_the_deck(
        tmp_path, seen, argv, size, theme):
    src = tmp_path / "talk.md"
    src.write_text(DECK)
    _run(str(src), *argv)
    assert seen == [(size, _bg(theme))]


def test_a_deck_without_settings_gets_the_defaults(tmp_path, seen):
    src = tmp_path / "talk.md"
    src.write_text("# Hello\n")
    _run(str(src))
    assert seen == [(SIXTEEN_NINE, _bg("light"))]


def test_the_help_says_which_way_round_it_is(capsys):
    with pytest.raises(SystemExit):
        _run("--help")
    out = " ".join(capsys.readouterr().out.split())
    assert "overrides the frontmatter" in out
    assert "overridden by frontmatter" not in out


def test_installing_a_theme_prints_the_folder_it_went_into(tmp_path, monkeypatch,
                                                           capsys):
    themes = tmp_path / "themes"
    monkeypatch.setattr(theme_loader, "user_themes_dir", lambda: themes)
    monkeypatch.setattr("presence.slides.cli.install_theme",
                        lambda src, replace=False: theme_install.install_theme(
                            src, themes, replace=replace))
    archive = tmp_path / "download.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("harbour-theme/theme.json",
                    json.dumps({"name": "Harbour", "slug": "harbour"}))

    _run("--install-theme", str(archive))

    location = [l for l in capsys.readouterr().out.splitlines()
                if "Location:" in l]
    assert location == [f"  Location: {(themes / 'harbour-theme').resolve()}"]
    assert (themes / "harbour-theme" / "theme.json").exists()
