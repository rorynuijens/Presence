"""
test_unused_names.py — Nothing in src/ is there for the tests alone (I63).

A function that only a test calls looks used: it is covered, a search finds
it, and every change has to keep it working.  This lists each function,
class, property and constant whose name appears nowhere in the app but where
it is made.

It compares names, not meanings, so one that shares its name with something
that is used gets past it.  What GTK or a library calls by name is in CALLED.
"""

import ast
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src" / "presence"

#: Called by a library, by the name it gives.
CALLED = {
    "on_modified", "on_created", "on_moved",      # watchdog
    "http_open", "https_open",                    # urllib
    "enqueue",                                    # logging's QueueHandler
}
#: The methods GObject and Python call.
CALLED_BY_FORM = re.compile(r"do_\w+|__\w+__")


def _bindings(node: ast.AST) -> list[str]:
    """The names a module or a class gives its own things."""
    names = []
    for item in getattr(node, "body", []):
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.append(item.name)
        elif isinstance(item, ast.Assign):
            names += [t.id for t in item.targets if isinstance(t, ast.Name)]
        elif isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
            names.append(item.target.id)
    return names


def _is_template_part(node: ast.AST, name: str) -> bool:
    """Whether *name* is a widget of the class's template, reached by name."""
    return any(isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name)
               and item.target.id == name and item.value is not None
               and "Template.Child" in ast.unparse(item.value)
               for item in getattr(node, "body", []))


def unused_names(src: Path) -> list[str]:
    """Every name under *src* that is made there and never mentioned again."""
    code = {path: path.read_text(encoding="utf-8") for path in src.rglob("*.py")}
    said: Counter[str] = Counter()
    for text in code.values():
        # Comments do not count as use.  Text does: a signal or an action can
        # be named in one, and so can a widget in a type hint.
        said.update(re.findall(r"\w+", re.sub(r"(?m)#.*$", "", text)))
    for path in src.rglob("*.blp"):
        said.update(re.findall(r"\w+", path.read_text(encoding="utf-8")))
    found = []
    for path, text in code.items():
        for node in ast.walk(ast.parse(text)):
            if not isinstance(node, (ast.Module, ast.ClassDef)):
                continue
            found += [f"{path.relative_to(src)}: {name}" for name in _bindings(node)
                      if said[name] == 1 and name not in CALLED
                      # A widget another .blp uses: named by its class, by its
                      # own template, and there.
                      and said[f"Presence{name}"] < 3
                      and not CALLED_BY_FORM.fullmatch(name)
                      and not _is_template_part(node, name)]
    return sorted(found)


def test_every_name_is_used_by_the_app():
    assert unused_names(SRC) == []


def test_the_search_would_find_one(tmp_path):
    (tmp_path / "a.py").write_text(
        "LIMIT = 3\nSPARE = 4\n\n\nclass Thing:\n    def used(self): ...\n"
        "    def do_close(self): ...\n    def for_tests(self): ...\n\n\n"
        "Thing().used(LIMIT)   # for_tests\n")
    assert unused_names(tmp_path) == ["a.py: SPARE", "a.py: for_tests"]
