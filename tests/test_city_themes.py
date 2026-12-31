"""The themes named after cities, which come with Presence (decision 0034)."""
import json
import logging

import pytest

from presence.slides import theme_loader
from presence.slides.bundle import carry_theme
from presence.slides.theme_install import (FONT_SUFFIXES, install_theme,
                                           uninstall_theme)
from presence.slides.theme_loader import (CITY_THEMES_DIR, comes_with_presence,
                                          load_all_themes)

CITIES = {"amsterdam", "beijing", "berlin", "cairo", "copenhagen", "istanbul",
          "izmir", "kyoto", "lagos", "london", "mumbai", "new-york", "paris",
          "sanfrancisco", "saopaulo", "stockholm", "sydney", "tokyo", "ulft",
          "vienna"}


@pytest.fixture
def themes_dir(tmp_path, monkeypatch):
    folder = tmp_path / "data" / "themes"
    folder.mkdir(parents=True)
    monkeypatch.setattr(theme_loader, "user_themes_dir", lambda: folder)
    monkeypatch.setattr(theme_loader, "_flatpak_host_themes_dir", lambda: None)
    theme_loader.invalidate_theme_cache()
    yield folder
    theme_loader.invalidate_theme_cache()


def _my_paris(tmp_path):
    source = tmp_path / "mine"
    source.mkdir()
    (source / "theme.json").write_text(json.dumps(
        {"name": "My Paris", "slug": "paris", "accent": "#123456"}))
    return source


def test_the_cities_and_no_other_theme_come_with_presence(alone, themes_dir, caplog):
    with caplog.at_level(logging.WARNING):
        themes = load_all_themes()
    assert {p.name for p in CITY_THEMES_DIR.iterdir()} == CITIES
    assert set(themes) == CITIES | {"light", "dark"}
    assert all(comes_with_presence(t) for t in themes.values())
    assert not caplog.records


@pytest.mark.parametrize("slug", sorted(CITIES))
def test_a_city_theme_has_its_licences(slug):
    folder = CITY_THEMES_DIR / slug
    assert json.loads((folder / "theme.json").read_text("utf-8"))["license"] == "CC0-1.0"
    assert "CC0 1.0 Universal" in (folder / "LICENSE.txt").read_text("utf-8")
    texts = [p.name.removeprefix("OFL-").removesuffix(".txt").replace("-", "").lower()
             for p in (folder / "fonts").glob("OFL-*.txt")]
    fonts = [p for p in (folder / "fonts").iterdir() if p.suffix in FONT_SUFFIXES]
    assert fonts
    for font in fonts:
        name = font.stem.replace("-", "").lower()
        assert any(name.startswith(t) for t in texts), f"no licence for {font.name}"


@pytest.mark.parametrize("family", ["Lato", "PlayfairDisplay", "LibreBaskerville",
                                    "Federo", "Liberation", "IBM-Plex"])
def test_a_font_with_a_reserved_name_is_not_a_cut_down_one(family):
    found = list(CITY_THEMES_DIR.glob(f"*/fonts/{family}*.*"))
    # The cut-down web fonts were .woff2; the originals are .ttf.
    assert found and {p.suffix for p in found} == {".ttf"}


def test_a_theme_somebody_installed_wins_until_it_is_removed(themes_dir, tmp_path):
    install_theme(_my_paris(tmp_path))
    mine = load_all_themes()["paris"]
    assert mine.accent == "#123456" and not comes_with_presence(mine)
    uninstall_theme("paris")
    assert load_all_themes()["paris"].name == "Paris"
    with pytest.raises(ValueError, match="built-in"):
        uninstall_theme("paris")
    assert (CITY_THEMES_DIR / "paris" / "theme.json").exists()


def test_a_city_theme_can_be_copied_but_not_changed(gtk, themes_dir):
    import presence.theme_manager_ui as tmu
    rows = {r.get_title(): r for r in tmu.ThemesPage(gtk.Window(), "16:9")._rows}
    paris = rows["Paris"]
    assert paris._copy_btn.get_visible()
    assert not paris._edit_btn.get_visible() and not paris._uninstall_btn.get_visible()


def test_a_bundle_carries_a_city_theme(themes_dir, tmp_path):
    folder = tmp_path / "deck"
    folder.mkdir()
    carry_theme(folder, "---\ntheme: tokyo\n---\n\n# Hi\n")
    assert (folder / "theme" / "LICENSE.txt").exists()
