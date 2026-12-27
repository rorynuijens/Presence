"""
test_archive_limits.py — A zip from someone else cannot take over the disk.

A .pres bundle and a theme package are both zips, and both can arrive from
another person.  Neither used to have any limit on what it unpacked to, so a
few kilobytes could fill /tmp.  A theme zip was unpacked into whatever folder
its first entry named, so a zip with two folders spilled the second among the
installed themes, and a folder name that matched another theme replaced that
theme without a word.
"""

import json
import zipfile
from pathlib import Path

import pytest

from presence.slides import archive
from presence.slides import theme_loader
from presence.slides.theme_install import ThemeExistsError, install_theme


@pytest.fixture
def themes_dir(tmp_path, monkeypatch):
    d = tmp_path / "data" / "themes"
    d.mkdir(parents=True)
    monkeypatch.setattr(theme_loader, "user_themes_dir", lambda: d)
    monkeypatch.setattr(theme_loader, "_flatpak_host_themes_dir", lambda: None)
    return d


def theme_json(name: str, slug: str, accent: str = "#ba5d00") -> str:
    return json.dumps({"name": name, "slug": slug, "accent": accent})


def make_zip(path: Path, entries: dict[str, str | bytes]) -> Path:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return path


def install_folder(themes_dir: Path, folder: str, name: str, slug: str) -> Path:
    d = themes_dir / folder
    d.mkdir()
    (d / "theme.json").write_text(theme_json(name, slug))
    (d / "theme.css").write_text("/* mine */")
    return d


# ── Size and count ────────────────────────────────────────────────────────────

def test_a_theme_zip_that_unpacks_past_the_limit_is_refused(tmp_path, themes_dir):
    # Zeros compress to almost nothing: this file is well under a megabyte
    # on disk and would unpack to more than the theme limit.
    big = b"\0" * (archive.THEME_MAX_BYTES + 1)
    bomb = make_zip(tmp_path / "bomb.zip", {
        "bomb/theme.json": theme_json("Bomb", "bomb"),
        "bomb/fonts/huge.ttf": big,
    })
    assert bomb.stat().st_size < 2 * 1024 ** 2
    with pytest.raises(archive.ArchiveRefused, match="unpack to"):
        install_theme(bomb)
    assert list(themes_dir.iterdir()) == []
    # The staging folder beside the themes folder is cleaned up as well.
    assert [p.name for p in themes_dir.parent.iterdir()] == ["themes"]


def test_a_zip_with_too_many_entries_is_refused(tmp_path):
    path = make_zip(tmp_path / "many.zip",
                    {f"t/{i}.txt": "" for i in range(11)})
    with zipfile.ZipFile(path) as zf:
        with pytest.raises(archive.ArchiveRefused, match="11 files"):
            archive.check_archive(zf, max_bytes=10 ** 9, max_entries=10)


def test_an_entry_that_climbs_out_is_refused(tmp_path):
    path = make_zip(tmp_path / "slip.zip", {"../../evil.txt": "x"})
    with zipfile.ZipFile(path) as zf:
        with pytest.raises(archive.ArchiveRefused, match="outside"):
            archive.safe_extract(zf, tmp_path / "out", max_bytes=10 ** 9,
                                 max_entries=10)
    assert not (tmp_path.parent / "evil.txt").exists()


def test_a_bundle_over_the_limit_is_refused_on_open(tmp_path, monkeypatch):
    from tests.test_document_controller import controller
    from presence import pres_folder, scratch

    monkeypatch.setattr(pres_folder, "PRES_MAX_BYTES", 1000)
    work = tmp_path / "work"

    def mkdtemp(**_):
        work.mkdir()
        return str(work)
    monkeypatch.setattr(scratch.tempfile, "mkdtemp", mkdtemp)
    pres = make_zip(tmp_path / "talk.pres", {
        "slides.md": "# Hi",
        "assets/big.png": b"\0" * 5000,
    })
    doc, win = controller()
    doc.open_pres_file(pres)
    assert win.errors and "unpack" in win.errors[0]
    assert doc.pres_path is None
    assert not work.exists()


# ── One folder, and only its own theme replaced ───────────────────────────────

def test_a_theme_zip_with_two_folders_is_refused(tmp_path, themes_dir):
    install_folder(themes_dir, "other", "Other", "other")
    two = make_zip(tmp_path / "two.zip", {
        "mine/theme.json": theme_json("Mine", "mine"),
        "other/theme.json": theme_json("Imposter", "imposter"),
    })
    with pytest.raises(ValueError, match="single folder"):
        install_theme(two)
    assert (themes_dir / "other" / "theme.css").read_text() == "/* mine */"
    assert sorted(p.name for p in themes_dir.iterdir()) == ["other"]


def test_a_theme_zip_with_loose_files_at_its_root_is_refused(tmp_path, themes_dir):
    loose = make_zip(tmp_path / "loose.zip", {
        "theme.json": theme_json("Loose", "loose"),
    })
    with pytest.raises(ValueError, match="single folder"):
        install_theme(loose)


def test_a_folder_name_clash_never_replaces_a_different_theme(tmp_path, themes_dir):
    install_folder(themes_dir, "berlin", "Berlin", "berlin")
    clash = make_zip(tmp_path / "clash.zip", {
        "berlin/theme.json": theme_json("Paris", "paris"),
    })
    t = install_theme(clash)
    assert t.slug == "paris"
    # Berlin is untouched, and Paris got a folder of its own.
    assert (themes_dir / "berlin" / "theme.css").read_text() == "/* mine */"
    assert json.loads((themes_dir / "berlin" / "theme.json").read_text())["slug"] == "berlin"
    assert (themes_dir / "paris" / "theme.json").is_file()


def test_the_same_theme_is_replaced_only_when_asked(tmp_path, themes_dir):
    install_folder(themes_dir, "mine", "Mine", "mine")
    newer = make_zip(tmp_path / "newer.zip", {
        "mine/theme.json": theme_json("Mine", "mine", accent="#0a3d62"),
    })
    with pytest.raises(ThemeExistsError) as info:
        install_theme(newer)
    assert info.value.name == "Mine"
    assert (themes_dir / "mine" / "theme.css").exists()        # nothing changed

    t = install_theme(newer, replace=True)
    assert t.accent == "#0a3d62"
    assert not (themes_dir / "mine" / "theme.css").exists()    # it was replaced
    assert sorted(p.name for p in themes_dir.iterdir()) == ["mine"]


def test_the_same_theme_in_a_differently_named_folder_is_still_the_same_theme(
        tmp_path, themes_dir):
    install_folder(themes_dir, "My Theme v1", "Mine", "mine")
    newer = make_zip(tmp_path / "newer.zip", {
        "mine-v2/theme.json": theme_json("Mine", "mine", accent="#0a3d62"),
    })
    with pytest.raises(ThemeExistsError):
        install_theme(newer)
    install_theme(newer, replace=True)
    # Replaced in place: one copy, not two.
    assert [p.name for p in themes_dir.iterdir()] == ["My Theme v1"]


def test_installing_from_a_folder_follows_the_same_rules(tmp_path, themes_dir):
    install_folder(themes_dir, "mine", "Mine", "mine")
    src = tmp_path / "src" / "mine"
    src.mkdir(parents=True)
    (src / "theme.json").write_text(theme_json("Mine", "mine"))
    with pytest.raises(ThemeExistsError):
        install_theme(src)
