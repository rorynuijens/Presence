"""
One application ID, everywhere it has to be written.

The ID is ``presence.app_id.APP_ID``.  The files that cannot import it — the
manifest, the desktop file, the metainfo, the build and the publishing
script — are held to the same string here, and so are their own names.

The ID until 1.4.0 survives in exactly the lines that move an existing
install across: the desktop file's ``X-Flatpak-RenamedFrom``, the metainfo's
``<replaces>`` and ``<provides>``, and the end-of-life rebase in
``publish-repo.sh``.  Anywhere else it is a leftover that would keep the old
name alive, so it fails here.  ``docs/`` records history and is exempt, as
is this file, which has to name it to look for it.
"""

from __future__ import annotations

import json
import re
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

from presence.app_id import APP_ID, RESOURCE_BASE

ROOT = Path(__file__).resolve().parent.parent
OLD_ID = "io.gitlab.gtk4_apps1.Presence"

MANIFEST = ROOT / f"{APP_ID}.json"
DESKTOP  = ROOT / "data" / f"{APP_ID}.desktop"
METAINFO = ROOT / "data" / f"{APP_ID}.metainfo.xml"
MIME     = ROOT / "data" / f"{APP_ID}.mime.xml"
ICON     = ROOT / f"{APP_ID}.svg"
PUBLISH  = ROOT / "build-aux" / "publish-repo.sh"

# Where the old ID may still appear, line by line.
MIGRATION_LINES = {
    DESKTOP:  [f"X-Flatpak-RenamedFrom={OLD_ID}.desktop;"],
    METAINFO: [f"<id>{OLD_ID}</id>", f"<id>{OLD_ID}.desktop</id>"],
    PUBLISH:  [f"renamed_from={OLD_ID}"],
}

# Not the project: build output, caches, environments, local settings.
_SKIP_DIRS = {".git", "_build", "build", ".flatpak-builder", ".venv", "venv",
              "__pycache__", ".pytest_cache", ".claude"}


def _repo_files():
    """What the repository holds: what git tracks, or the tree without git."""
    try:
        listed = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT,
                                capture_output=True, check=True).stdout
        paths = [ROOT / name for name in listed.decode().split("\0") if name]
    except (OSError, subprocess.CalledProcessError):
        paths = [p for p in ROOT.rglob("*")
                 if not any(part in _SKIP_DIRS or part.endswith(".egg-info")
                            for part in p.relative_to(ROOT).parts)]
    for path in paths:
        if path.relative_to(ROOT).parts[0] == "docs":
            continue
        if path.is_file() and path != Path(__file__).resolve():
            yield path


def test_the_old_id_appears_only_in_the_migration_lines():
    strays = []
    for path in _repo_files():
        data = path.read_bytes()
        if OLD_ID.encode() not in data:
            continue
        allowed = MIGRATION_LINES.get(path, [])
        for number, line in enumerate(data.decode("utf-8", "replace").splitlines(), 1):
            if OLD_ID in line and line.strip() not in allowed:
                strays.append(f"{path.relative_to(ROOT)}:{number}: {line.strip()}")
    assert strays == []


def test_every_migration_line_is_still_there():
    """Taking one out strands the installs it was there to move."""
    for path, lines in MIGRATION_LINES.items():
        present = {line.strip() for line in path.read_text().splitlines()}
        for line in lines:
            assert line in present, f"{path.name} lost: {line}"


def test_the_files_named_after_the_id_exist():
    for path in (MANIFEST, DESKTOP, METAINFO, MIME, ICON):
        assert path.is_file(), path.relative_to(ROOT)


def test_the_manifest_builds_the_app_under_the_id():
    manifest = json.loads(MANIFEST.read_text())
    assert manifest["app-id"] == APP_ID
    commands = "\n".join(
        command
        for module in manifest["modules"] if isinstance(module, dict)
        for command in module.get("build-commands", []))
    for installed in (f"/app/share/applications/{APP_ID}.desktop",
                      f"/app/share/metainfo/{APP_ID}.metainfo.xml",
                      f"/app/share/mime/packages/{APP_ID}.mime.xml",
                      f"/app/share/icons/hicolor/scalable/apps/{APP_ID}.svg"):
        assert installed in commands, installed


def test_the_desktop_file_names_the_icon_by_the_id():
    lines = DESKTOP.read_text().splitlines()
    assert f"Icon={APP_ID}" in lines


def test_the_metainfo_is_the_same_app():
    tree = ET.parse(METAINFO)
    assert tree.findtext("id") == APP_ID
    assert tree.findtext("launchable") == f"{APP_ID}.desktop"
    assert tree.findtext("replaces/id") == OLD_ID
    assert tree.findtext("provides/id") == f"{OLD_ID}.desktop"


def test_the_build_and_ci_name_the_same_files():
    meson = (ROOT / "meson.build").read_text()
    assert f"'{APP_ID}.svg'" in meson
    assert f"'data/{APP_ID}.desktop'" in meson
    assert f"'data/{APP_ID}.metainfo.xml'" in meson
    workflow = (ROOT / ".github" / "workflows" / "flatpak.yml").read_text()
    assert f"manifest-path: {APP_ID}.json" in workflow


def test_the_repository_is_published_under_the_id():
    script = PUBLISH.read_text()
    assert f"app_id={APP_ID}" in script.splitlines()
    assert '--end-of-life-rebase="$renamed_from=$app_id"' in script


def test_the_resource_base_is_the_id_as_a_path():
    assert RESOURCE_BASE == "/" + APP_ID.replace(".", "/")


def test_no_source_file_writes_the_id_itself():
    """Everything in src/ imports it, so there is one place to change."""
    literal = re.compile(r"""["']io\.(github|gitlab)\.[\w.]+["']""")
    offenders = [
        f"{path.relative_to(ROOT)}: {m.group(0)}"
        for path in (ROOT / "src" / "presence").rglob("*.py")
        if path.name != "app_id.py"
        for m in literal.finditer(path.read_text())
    ]
    assert offenders == []
