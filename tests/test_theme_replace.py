"""
test_theme_replace.py — Installing over a theme asks first, everywhere.

The library refuses to replace a theme of the same name unless told to
(see test_archive_limits.py).  These check the three doors that install
themes: the manage page asks the writer and the CLI wants ``--replace``.
The theme editor's Save, which has already checked the name, replaces; that
is pinned in test_theme_editor.py.
"""

import json
import sys
import zipfile

import pytest

from presence.slides import theme_loader


@pytest.fixture
def themes_dir(tmp_path, monkeypatch):
    d = tmp_path / "data" / "themes"
    d.mkdir(parents=True)
    monkeypatch.setattr(theme_loader, "user_themes_dir", lambda: d)
    monkeypatch.setattr(theme_loader, "_flatpak_host_themes_dir", lambda: None)
    (d / "mine").mkdir()
    (d / "mine" / "theme.json").write_text(json.dumps(
        {"name": "Mine", "slug": "mine", "accent": "#111111"}))
    return d


@pytest.fixture
def newer(tmp_path):
    z = tmp_path / "mine.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("mine/theme.json", json.dumps(
            {"name": "Mine", "slug": "mine", "accent": "#0a3d62"}))
    return z


def accent(themes_dir) -> str:
    return json.loads((themes_dir / "mine" / "theme.json").read_text())["accent"]


def test_the_manage_page_asks_and_replaces_on_yes(themes_dir, newer, gtk,
                                                  monkeypatch):
    import presence.theme_manager_ui as tmu

    class NowThread:
        def __init__(self, target, daemon=None):
            self._target = target

        def start(self):
            self._target()

    asked, said = [], []
    monkeypatch.setattr(tmu.threading, "Thread", NowThread)
    monkeypatch.setattr(tmu.GLib, "idle_add", lambda fn, *a: fn(*a))
    monkeypatch.setattr(tmu, "load_all_themes", lambda: {})
    monkeypatch.setattr(tmu, "ask_replace_theme",
                        lambda over, name, on_replace: asked.append((name, on_replace)))
    window = gtk.Window()
    window.show_toast = lambda text, **_k: said.append(text)
    page = tmu.ThemesPage(window, "16:9")

    page.install(newer)
    assert [name for name, _yes in asked] == ["Mine"] and said == []
    assert accent(themes_dir) == "#111111"

    asked[0][1]()                               # the Replace button
    assert said == ["Theme “Mine” installed"]
    assert accent(themes_dir) == "#0a3d62"


def _run_cli(*argv):
    from presence.slides.cli import main
    old, sys.argv = sys.argv, ["presence-cli", *argv]
    try:
        main()
    finally:
        sys.argv = old


def test_the_cli_refuses_without_replace(themes_dir, newer):
    with pytest.raises(SystemExit) as info:
        _run_cli("--install-theme", str(newer))
    assert "--replace" in str(info.value.code)
    assert accent(themes_dir) == "#111111"


def test_the_cli_replaces_with_replace(themes_dir, newer, capsys):
    _run_cli("--install-theme", str(newer), "--replace")
    assert accent(themes_dir) == "#0a3d62"
