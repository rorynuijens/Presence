"""
test_model_no_gtk.py — The document model never needs GTK.

The command-line tool reads decks through presence.model, and it runs where
PyGObject is not installed.  So the model is imported here in a fresh
interpreter with ``gi`` made unimportable, and a deck is read with it.
"""

import subprocess
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src"

PROBE = """
import sys
sys.modules["gi"] = None            # any `import gi` now fails
from presence.model import parse_deck
deck = parse_deck("---\\ntheme: x\\n---\\n\\n# A\\n\\n---\\n\\n# B\\n")
assert [s.title for s in deck.slides] == ["A", "B"]
assert not any(name == "gi" or name.startswith("gi.")
               for name, mod in sys.modules.items() if mod is not None)
print("ok")
"""


def test_the_model_reads_a_deck_without_gi():
    result = subprocess.run(
        [sys.executable, "-c", PROBE], capture_output=True, text=True,
        env={"PYTHONPATH": str(SRC), "PATH": "/usr/bin:/bin"},
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "ok"
