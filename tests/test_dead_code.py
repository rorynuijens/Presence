"""
test_dead_code.py — Code that could not run stays gone, and one piece now runs (#28).

Presence needs GTK 4.12 or later and libadwaita 1.4 or later (the Flatpak
has GTK 4.22).  Fallbacks for anything older were code no build could
reach: CssProvider.load_from_data() for when load_from_string() is
missing, and a hand-built row for when Adw.SpinRow is missing.

configure_logging() was the opposite: written, documented, and never
called, so PRESENCE_DEBUG did nothing.  main() calls it now.
"""

import logging
import re
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "src" / "presence"


def test_no_fallback_for_gtk_older_than_4_12():
    for path in SRC.rglob("*.py"):
        assert "load_from_data(" not in path.read_text(), path


def test_no_fallback_for_libadwaita_older_than_1_4():
    text = (SRC / "settings_dialog.py").read_text()
    assert "except AttributeError" not in text
    assert "_spin_btn" not in text


def test_main_sets_up_logging_before_the_application(monkeypatch):
    pytest.importorskip("gi")
    from presence import application
    order = []
    monkeypatch.setattr(application, "configure_logging",
                        lambda: order.append("logging"))

    class FakeApp:
        def __init__(self):
            order.append("app")

        def run(self, argv):
            return 0
    monkeypatch.setattr(application, "Application", FakeApp)
    assert application.main() == 0
    assert order == ["logging", "app"]


@pytest.fixture
def clean_root():
    root = logging.getLogger()
    saved = root.handlers[:], root.level
    root.handlers[:] = []
    yield root
    root.handlers[:], root.level = saved


def test_presence_debug_turns_on_debug_messages(clean_root, monkeypatch):
    from presence.app_logging import configure_logging
    monkeypatch.setenv("PRESENCE_DEBUG", "1")
    clean_root.handlers[:] = []          # pytest adds its own per test
    configure_logging()
    assert clean_root.level == logging.DEBUG
    assert len(clean_root.handlers) == 1


def test_without_it_only_warnings_are_shown(clean_root, monkeypatch):
    from presence.app_logging import configure_logging
    monkeypatch.delenv("PRESENCE_DEBUG", raising=False)
    clean_root.handlers[:] = []
    configure_logging()
    configure_logging()
    assert clean_root.level == logging.WARNING
    assert len(clean_root.handlers) == 1
