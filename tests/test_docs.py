"""
test_docs.py — CLAUDE.md stays short, and names only what is there.

It is read at the start of every session, so its length is a cost, and a file
it names that has since moved sends the reader looking for nothing.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src" / "presence"
DECISIONS = ROOT / "docs" / "decisions"
GUIDE = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
PROSE = re.sub(r"^```.*?^```", "", GUIDE, flags=re.S | re.M)


def _tables() -> str:
    return "\n".join(line for line in GUIDE.splitlines() if line.startswith("| "))


def test_it_is_under_150_lines_of_ordinary_length():
    lines = GUIDE.splitlines()
    assert len(lines) < 150
    assert max(map(len, lines)) <= 120


def test_every_path_it_names_exists():
    paths = {word for quoted in re.findall(r"`([^`\n]+)`", PROSE)
             for word in quoted.split()[:1]
             if re.fullmatch(r"[\w./-]+(/|\.(py|md|sh|toml|build|xml))", word)}
    assert len(paths) > 15
    missing = [path for path in sorted(paths)
               if not any((base / path).exists()
                          for base in (ROOT, SRC, SRC / "slides"))]
    assert missing == []


def test_every_module_in_its_tables_exists():
    names = set(re.findall(r"`(\w+)`", _tables()))
    names = {name + "controller" if name.endswith("_") else name for name in names}
    assert len(names) > 40
    missing = [name for name in sorted(names)
               if not any((base / f"{name}.py").exists()
                          for base in (SRC, SRC / "slides"))]
    assert missing == []


def test_every_decision_it_cites_is_a_note():
    cited = {number for group in re.findall(r"\((\d{4}(?:, \d{4})*)\)", GUIDE)
             for number in group.split(", ")}
    assert len(cited) > 10
    for number in sorted(cited):
        assert list(DECISIONS.glob(f"{number}-*.md")), number


def test_the_index_lists_every_decision():
    index = (DECISIONS / "README.md").read_text(encoding="utf-8")
    for note in DECISIONS.glob("[0-9]*.md"):
        assert f"({note.name})" in index, note.name
