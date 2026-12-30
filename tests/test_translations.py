"""
test_translations.py — The window speaks the writer's language.

What is checked:

*  Every piece of interface text in the GTK frontend is marked for
   translation (tests/i18n_scan.py says what counts as interface text).
*  The marks are usable: ``_()`` is given a literal, which xgettext can
   read; a message with ``{placeholders}`` is formatted with exactly those
   names, so a translation cannot raise KeyError; and no function binds
   ``_`` to something else, as ``def f(self, *_)`` or ``for _ in`` do, while
   also calling ``_()``.
*  ``po/POTFILES`` lists the files that hold marks, ``po/presence.pot`` is
   what xgettext extracts from them now, and every language in
   ``po/LINGUAS`` is complete, compiles, and keeps every placeholder.
*  Dutch actually reaches the window.
*  ``slides/`` and ``model/`` write English and look nothing up.  What they
   have to tell a person is a ``Message``, which the window translates
   (tests/test_in_your_language.py).

The tests that need GNU gettext's tools skip without them.  CI installs
them.  After changing interface text, run build-aux/update-translations.sh.
"""

import ast
import json
import os
import re
import shutil
import string
import subprocess
import sys

import pytest

from tests import i18n_scan as scan

ROOT = scan.ROOT
PO = ROOT / "po"
LINGUAS = (PO / "LINGUAS").read_text().split()

needs_gettext = pytest.mark.skipif(
    not all(shutil.which(t) for t in ("xgettext", "msgfmt", "msgattrib")),
    reason="needs GNU gettext's tools")


def _trees():
    for path in scan.frontend_files():
        yield path, ast.parse(path.read_text(encoding="utf-8"))


def _fields(text: str) -> set[str]:
    return {name.split(".")[0].split("[")[0]
            for _lit, name, _spec, _conv in string.Formatter().parse(text)
            if name is not None}


def _is_marker(node: ast.AST) -> bool:
    return (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id in ("_", "ngettext"))


# ── The marks ────────────────────────────────────────────────────────────────

def test_every_interface_string_is_marked():
    assert [str(u) for u in scan.all_unmarked()] == []


def test_marks_are_given_literals():
    found = []
    for path, tree in _trees():
        for node in ast.walk(tree):
            if _is_marker(node):
                n = 2 if node.func.id == "ngettext" else 1
                for arg in node.args[:n]:
                    if not (isinstance(arg, ast.Constant) and isinstance(arg.value, str)):
                        found.append(f"{path.name}:{node.lineno}")
    assert found == []


def test_placeholders_match_what_is_formatted():
    problems = []
    for path, tree in _trees():
        formatted = set()
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "format" and _is_marker(node.func.value)):
                marker = node.func.value
                formatted.add(id(marker))
                texts = [a.value for a in marker.args[:2]
                         if isinstance(a, ast.Constant) and isinstance(a.value, str)]
                given = {kw.arg for kw in node.keywords}
                for text in texts:
                    if _fields(text) != given:
                        problems.append(f"{path.name}:{node.lineno} {text!r} given {sorted(given)}")
        for node in ast.walk(tree):
            if _is_marker(node) and id(node) not in formatted:
                for arg in node.args[:1]:
                    if isinstance(arg, ast.Constant) and _fields(str(arg.value)):
                        problems.append(f"{path.name}:{node.lineno} {arg.value!r} is never formatted")
    assert problems == []


def _binds_underscore(fn) -> bool:
    a = fn.args
    names = [x.arg for x in a.posonlyargs + a.args + a.kwonlyargs]
    names += [x.arg for x in (a.vararg, a.kwarg) if x is not None]
    if "_" in names:
        return True
    if isinstance(fn, ast.Lambda):
        return False
    for node in ast.walk(fn):
        targets = []
        if isinstance(node, (ast.For, ast.AsyncFor, ast.With)):
            targets = [node.target] if isinstance(node, (ast.For, ast.AsyncFor)) else \
                      [i.optional_vars for i in node.items if i.optional_vars]
        elif isinstance(node, ast.Assign):
            targets = node.targets
        for t in targets:
            if any(isinstance(n, ast.Name) and n.id == "_" for n in ast.walk(t)):
                return True
    return False


def test_no_function_hides_the_translation_function():
    found = []
    for path, tree in _trees():
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                continue
            body = fn.body if isinstance(fn.body, list) else [fn.body]
            calls = any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                        and n.func.id == "_" for b in body for n in ast.walk(b))
            if calls and _binds_underscore(fn):
                found.append(f"{path.name}:{fn.lineno}")
    assert found == []


def test_the_scanner_catches_an_unmarked_label(tmp_path):
    bad = tmp_path / "bad.py"
    bad.write_text('button.set_label("Save")\nbutton.set_icon_name("x-y")\n'
                   'button.set_label(_("Open"))\n')
    assert [u.text for u in scan.unmarked_in(bad)] == ["Save"]


def test_the_scanner_catches_an_unmarked_blueprint_string(tmp_path):
    bad = tmp_path / "bad.blp"
    bad.write_text('  title: "Save";\n  title: _("Open");\n'
                   '  icon-name: "x-y";\n  tooltip-text: "Close it";\n')
    assert [u.text for u in scan.unmarked_in_blueprint(bad)] == ["Save", "Close it"]


# ── The catalogue ────────────────────────────────────────────────────────────

def test_potfiles_lists_the_files_with_marks():
    listed = set((PO / "POTFILES").read_text().split())
    marked = {str(p.relative_to(ROOT)) for p in scan.frontend_files()
              if re.search(r"^from \.{1,2}i18n import .*\b(_|ngettext)\b",
                           p.read_text(encoding="utf-8"), re.M)}
    marked |= {str(p.relative_to(ROOT)) for p in scan.blueprint_files()
               if '_("' in p.read_text(encoding="utf-8")}
    marked |= {str(p.relative_to(ROOT)) for p in scan.library_files()
               if re.search(r'\b(Message|Counted)\(\s*"',
                            p.read_text(encoding="utf-8"))}
    assert listed == marked


def _msgids(pot_text: str) -> set[str]:
    """The msgids of a .po or .pot, read the simple way --no-wrap writes them."""
    ids, current = set(), None
    for line in pot_text.splitlines():
        if line.startswith("msgid "):
            current = ast.literal_eval(line[6:])
        elif line.startswith('"') and current is not None:
            current += ast.literal_eval(line)
        else:
            if current:
                ids.add(current)
            current = None
    return ids


@needs_gettext
def test_the_template_is_up_to_date(tmp_path):
    out = tmp_path / "fresh.pot"
    subprocess.run(
        ["xgettext", "--from-code=UTF-8",
         "--keyword=_", "--keyword=ngettext:1,2",
         "--keyword=Message:1", "--keyword=Counted:1,2",
         "--no-wrap", f"--files-from={PO / 'POTFILES'}", f"--output={out}"],
        cwd=ROOT, check=True, capture_output=True)
    fresh = _msgids(out.read_text())
    stored = _msgids((PO / "presence.pot").read_text())
    assert fresh == stored, "run build-aux/update-translations.sh"


@needs_gettext
@pytest.mark.parametrize("lang", LINGUAS)
def test_each_language_is_complete(lang):
    po = PO / f"{lang}.po"
    for flag in ("--untranslated", "--only-fuzzy"):
        left = subprocess.run(["msgattrib", flag, "--no-obsolete", str(po)],
                              capture_output=True, text=True, check=True).stdout
        assert _msgids(left) == set(), f"{lang}: {flag}"
    stored = _msgids((PO / "presence.pot").read_text())
    assert _msgids(po.read_text()) >= stored


@pytest.fixture(scope="module")
def compiled(tmp_path_factory):
    if not shutil.which("msgfmt"):
        pytest.skip("needs msgfmt")
    out = tmp_path_factory.mktemp("locale")
    subprocess.run(["sh", str(ROOT / "build-aux" / "compile-translations.sh"), str(out)],
                   check=True, capture_output=True)
    return out


@pytest.mark.parametrize("lang", LINGUAS)
def test_each_language_keeps_every_placeholder(compiled, lang):
    import gettext
    with open(compiled / lang / "LC_MESSAGES" / "presence.mo", "rb") as f:
        catalogue = gettext.GNUTranslations(f)._catalog
    # The form for more than one may have a gap that the other has not.
    many = {ast.literal_eval(one): ast.literal_eval(more) for one, more in re.findall(
        r'^msgid (".*")\nmsgid_plural (".*")$', (PO / "presence.pot").read_text(), re.M)}
    wrong = []
    for key, text in catalogue.items():
        msgid, form = key if isinstance(key, tuple) else (key, 0)
        msgid = many[msgid] if form else msgid
        if msgid and _fields(msgid) != _fields(text):
            wrong.append((msgid, text))
    assert wrong == []


def _run_in(compiled, code: str, lang: str = "nl",
            locale: str = "C.UTF-8") -> str:
    env = dict(os.environ, PRESENCE_LOCALEDIR=str(compiled), LANGUAGE=lang,
               LANG=locale, LC_ALL=locale, PYTHONPATH=str(ROOT / "src"))
    return subprocess.run([sys.executable, "-c", code], env=env, check=True,
                          capture_output=True, text=True).stdout.strip()


def test_dutch_is_what_a_dutch_writer_gets(compiled):
    out = _run_in(compiled, "from presence.i18n import _, ngettext\n"
                            "print(_('Save'))\n"
                            "print(ngettext('Exported {count} image to “{folder}”',"
                            " 'Exported {count} images to “{folder}”', 3)"
                            ".format(count=3, folder='x'))")
    assert out.splitlines() == ["Opslaan", "3 afbeeldingen geëxporteerd naar “x”"]


def test_a_language_with_no_catalogue_gets_english(compiled):
    out = _run_in(compiled, "from presence.i18n import _\nprint(_('Save'))", lang="xx")
    assert out == "Save"


def test_the_blueprint_files_come_up_in_dutch(gtk, compiled):
    # GTK translates these itself, through the C library, so Python having
    # found the catalogue proves nothing about them.  The C library ignores
    # LANGUAGE in the C locale, so this needs a real one.
    installed = subprocess.run(["locale", "-a"], capture_output=True,
                               text=True).stdout.split()
    real = [name for name in installed if name.lower().endswith("utf8")
            and not name.startswith("C.")]
    if not real:
        pytest.skip("needs an installed locale other than C")
    out = _run_in(compiled, """
import gi
gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk
Adw.init()
from presence.shortcuts import build_shortcuts_dialog
from presence.settings_dialog import SettingsDialog
from presence.prefs import EditorPrefs, PresentationPrefs
print(build_shortcuts_dialog().get_child() is not None)
dialog = SettingsDialog(PresentationPrefs(), EditorPrefs())
print(dialog._auto_indent_row.get_title())
from presence.welcome import WelcomePage
page = WelcomePage()
print(page.new_button.get_label(), page.open_button.get_label())
""", locale=real[0])
    assert out.splitlines() == ["True", "Automatisch inspringen",
                                "Nieuw beginnen Openen…"]


def test_an_installed_catalogue_is_found_beside_the_package(tmp_path, monkeypatch):
    # <prefix>/lib/pythonX/site-packages/presence/i18n.py finds
    # <prefix>/share/locale, which is where meson and the Flatpak put it.
    from presence import i18n
    monkeypatch.delenv("PRESENCE_LOCALEDIR", raising=False)
    package = tmp_path / "lib" / "python3" / "site-packages" / "presence"
    package.mkdir(parents=True)
    mo = tmp_path / "share" / "locale" / "nl" / "LC_MESSAGES" / "presence.mo"
    mo.parent.mkdir(parents=True)
    mo.write_bytes(b"")
    monkeypatch.setattr(i18n, "__file__", str(package / "i18n.py"))
    assert i18n.locale_dir() == tmp_path / "share" / "locale"


def test_the_flatpak_keeps_its_translations():
    # By default flatpak-builder moves translations into a .Locale extension
    # that neither the bundle nor the repository made from it contains, so
    # 1.10.0 was English everywhere.  build-aux/check-bundle.sh looks inside
    # the finished bundle in CI.
    manifest = ROOT / "io.github.rorynuijens.Presence.json"
    if not manifest.is_file():
        pytest.skip("Flatpak manifest not present in this checkout")
    assert json.loads(manifest.read_text()).get("separate-locales") is False


# ── What stays English ───────────────────────────────────────────────────────

@pytest.mark.parametrize("folder", ["slides", "model"])
def test_the_library_stays_english(folder):
    for path in (ROOT / "src" / "presence" / folder).rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "i18n" not in text and "gettext" not in text, path
