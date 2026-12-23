"""
test_ui_files.py — The Blueprint files, and the ways they reach a window.

Each check is a mistake that would otherwise show up late: a file left out of
the compiled resource, a template named after nothing, or a compiler in the
Flatpak that is not held to one version.
"""
import json
import re
import shutil
import subprocess
from pathlib import Path
from xml.etree import ElementTree

import pytest

from presence.app_id import RESOURCE_BASE

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "src" / "presence"
BLUEPRINTS = sorted((PACKAGE / "ui").glob("*.blp"))
NAMES = [p.stem for p in BLUEPRINTS]
TEMPLATE = re.compile(r"^template \$Presence(\w+)\s*:", re.M)


def test_every_blueprint_is_compiled_in():
    resource = ElementTree.parse(PACKAGE / "ui" / "presence.gresource.xml").find("gresource")
    assert resource.get("prefix") == f"{RESOURCE_BASE}/ui"
    assert sorted(f.text for f in resource) == [f"{n}.ui" for n in NAMES]

    meson = re.search(r"ui_names = \[(.*?)\]", (ROOT / "meson.build").read_text(), re.S)
    assert sorted(re.findall(r"'([\w-]+)'", meson[1])) == NAMES


@pytest.mark.parametrize("path", BLUEPRINTS, ids=lambda p: p.name)
def test_a_template_is_named_after_its_file(path):
    text = path.read_text(encoding="utf-8")
    assert 'translation-domain "presence";' in text
    for name in TEMPLATE.findall(text):
        assert re.sub(r"(?<!^)(?=[A-Z])", "-", name).lower() == path.stem


@pytest.mark.parametrize("name", NAMES)
def test_gtk_can_read_each_one(name):
    pytest.importorskip("gi")
    from gi.repository import Gio
    from presence.resources import ui_path
    data = Gio.resources_lookup_data(ui_path(name), Gio.ResourceLookupFlags.NONE)
    assert b'<interface domain="presence">' in data.get_data()


def test_a_missing_file_says_how_to_make_it(tmp_path, monkeypatch):
    pytest.importorskip("gi")
    from presence import resources
    monkeypatch.setattr(resources, "RESOURCE_FILE", tmp_path / "none.gresource")
    with pytest.raises(FileNotFoundError, match="compile-ui.sh"):
        resources._load.__wrapped__()


def test_the_flatpak_pins_the_compiler_and_uses_it():
    modules = json.loads(
        (ROOT / "io.github.rorynuijens.Presence.json").read_text())["modules"]
    names = [m["name"] for m in modules]
    assert names.index("blueprint-compiler") < names.index("presence")
    source, = modules[names.index("blueprint-compiler")]["sources"]
    assert source["tag"] and re.fullmatch(r"[0-9a-f]{40}", source["commit"])
    commands = modules[names.index("presence")]["build-commands"]
    install = next(i for i, c in enumerate(commands) if c.startswith("pip3 install"))
    # Before the install: pip copies the compiled file with the package.
    assert commands.index("sh build-aux/compile-ui.sh") < install


@pytest.mark.skipif(not (shutil.which("blueprint-compiler")
                         and shutil.which("glib-compile-resources")),
                    reason="needs blueprint-compiler and glib-compile-resources")
def test_strict_fails_on_a_warning(tmp_path):
    copy = tmp_path / "checkout"
    shutil.copytree(PACKAGE / "ui", copy / "src" / "presence" / "ui")
    shutil.copytree(ROOT / "build-aux", copy / "build-aux")
    ui = copy / "src" / "presence" / "ui" / "settings-dialog.blp"

    def strict():
        return subprocess.run(["sh", str(copy / "build-aux" / "compile-ui.sh"), "--strict"],
                              capture_output=True, text=True)

    assert strict().returncode == 0
    ui.write_text(ui.read_text().replace(
        "    Adw.PreferencesGroup {\n      title: _(\"Slideshow\");",
        "    Adw.PreferencesGroup {\n      Gtk.Statusbar {}\n\n      title: _(\"Slideshow\");"))
    result = strict()
    assert result.returncode == 1
    assert "Gtk.Statusbar is deprecated" in result.stderr
