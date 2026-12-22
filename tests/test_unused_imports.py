"""
test_unused_imports.py — Nothing in src/ imports a name it never uses (#28).

An unused import is a small lie about what a module depends on, and the
code base had collected twenty-one of them.  This keeps the count at zero.
It reads each file with the standard library's ast module, so it needs no
linter installed, and CI runs it with the rest of the suite.

A name counts as used when the module mentions it anywhere: in code, in an
annotation (including one written as a string), or in ``__all__``.  An
import made only to see whether a library is there carries ``# noqa`` on
its line.  Package ``__init__.py`` files are skipped, because importing a
name there is how a package offers it.
"""

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "src" / "presence"
FILES = sorted(p for p in SRC.rglob("*.py") if p.name != "__init__.py")


def _imported(tree: ast.Module) -> dict[str, int]:
    """Every name an import binds, and the line it is bound on."""
    names: dict[str, int] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                name = alias.asname or alias.name.split(".")[0]
                names.setdefault(name, node.lineno)
        elif isinstance(node, ast.ImportFrom):
            if node.module == "__future__":
                continue
            for alias in node.names:
                if alias.name != "*":
                    names.setdefault(alias.asname or alias.name, node.lineno)
    return names


def _names_in_string(text: str) -> set[str]:
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError:
        return set()
    return {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}


def _used(tree: ast.Module) -> set[str]:
    used: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            used.add(node.id)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            # A string annotation ("Deck | None"), or a name in __all__.
            if len(node.value) < 200:
                used |= _names_in_string(node.value)
                used.add(node.value)
    return used


def unused_imports(path: Path) -> list[str]:
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source, str(path))
    lines = source.splitlines()
    used = _used(tree)
    return [f"{path.relative_to(SRC.parent)}:{line} {name}"
            for name, line in _imported(tree).items()
            if name not in used and "noqa" not in lines[line - 1]]


@pytest.mark.parametrize("path", FILES, ids=lambda p: str(p.relative_to(SRC)))
def test_no_unused_imports(path):
    assert unused_imports(path) == []


def test_the_check_would_catch_one(tmp_path):
    bad = tmp_path / "presence" / "bad.py"
    bad.parent.mkdir()
    bad.write_text("import os\nfrom pathlib import Path\nimport sys  # noqa\n"
                   "def f(x: 'Path') -> None:\n    pass\n")
    global SRC
    saved, SRC = SRC, tmp_path / "presence"
    try:
        assert unused_imports(bad) == ["presence/bad.py:1 os"]
    finally:
        SRC = saved
