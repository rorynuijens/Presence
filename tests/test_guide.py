"""
test_guide.py — The deck Presence opens with the first time.

It teaches the syntax by using it, so it has to use only what is there and
all of what a beginner may need.  It opens as an unsaved deck, so its
pictures have to be found where the app is installed, and come along when the
reader saves it.
"""

import json
import logging
import re
from pathlib import Path

import pytest

from presence.model import parse_deck
from presence.slides import guide

ROOT = Path(__file__).resolve().parent.parent
SYNTAX = (ROOT / "docs" / "SYNTAX.md").read_text(encoding="utf-8")

#: For people who write themes, which the guide leaves out.
ADVANCED = {"custom_css"}


# ── The deck ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("theme", ["light", "dark"])
def test_it_builds_without_a_warning(theme, tmp_path, caplog):
    from presence.slides.convert import convert

    src = guide.FOLDER / "guide.md"
    pdf = tmp_path / "guide.pdf"
    with caplog.at_level(logging.WARNING):
        convert(src, pdf, theme, None, None, False)

    assert pdf.stat().st_size > 0
    assert [r.getMessage() for r in caplog.records
            if r.name.startswith("presence")] == []


@pytest.mark.parametrize("mark", ["---", "|||", "^^^", "+++", "<!-- agenda -->",
                                  "<!-- theme: dark -->", "<!-- number: off -->",
                                  "<!-- reveal: lists -->"])
def test_it_uses_every_mark(mark):
    outside_code = re.sub(r"^```.*?^```", "", guide.text(), flags=re.S | re.M)
    assert f"\n{mark}\n" in outside_code


def _documented_words() -> set[str]:
    """Every word of a table's first or second column in docs/SYNTAX.md."""
    words = set()
    pictures = SYNTAX.split("| Group | Words |")[1].split("\n\n")[0]
    words |= set(re.findall(r"`([\w-]+)`", pictures))
    settings = SYNTAX.split("| Key | What it does |")[1].split("\n\n")[0]
    for row in settings.splitlines()[2:]:
        words |= set(re.findall(r"`(\w+)`", row.split("|")[1]))
    words |= set(re.findall(r"`\[!(\w+)\]`", SYNTAX))
    words |= set(re.findall(r"`<!-- (\w+): ", SYNTAX))
    return words


def test_it_names_everything_a_beginner_can_write():
    words = _documented_words()
    assert {"left", "sepia", "footer", "caution", "class"} <= words
    text = guide.text()
    missing = {w for w in words - ADVANCED
               if not re.search(rf"(?<![\w-]){re.escape(w)}(?![\w-])", text)
               # blur1, blur20, tint-: the guide writes them its own way.
               and not re.fullmatch(r"blur\d+|tint-", w)}
    assert missing == set()


def test_every_slide_explains_itself():
    silent = [s.title for s in parse_deck(guide.text()).slides
              if not s.notes.strip() and not s.body.lstrip().startswith("# ")]
    assert silent == []


def test_its_pictures_are_there_and_all_used():
    used = {p.src for s in parse_deck(guide.text()).slides for p in s.images}
    there = {f"assets/{p.name}" for p in (guide.FOLDER / "assets").iterdir()}
    assert used == there


def test_both_ways_of_installing_take_it_along():
    meson = (ROOT / "meson.build").read_text(encoding="utf-8")
    assert "'src/presence/guide/guide.md'" in meson
    listed = meson.split("guide_pictures = [")[1].split("]")[0]
    assert (set(re.findall(r"'([\w.-]+)'", listed))
            == {p.name for p in (guide.FOLDER / "assets").iterdir()})
    project = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert '"guide/*.md"' in project and '"guide/assets/*"' in project


# ── The window ────────────────────────────────────────────────────────────────

@pytest.fixture
def window(app_factory, monkeypatch):
    pytest.importorskip("gi")
    from presence.window import MainWindow

    monkeypatch.setattr(MainWindow, "present", lambda self: None)
    return MainWindow(application=app_factory())


def _session() -> dict:
    import presence.session as session
    return json.loads(session._session_file().read_text())


def test_the_first_launch_opens_the_guide_and_the_next_does_not(app_factory,
                                                                monkeypatch):
    from presence.window import MainWindow
    monkeypatch.setattr(MainWindow, "present", lambda self: None)

    app = app_factory()
    app._on_activate(app)
    app._on_activate(app)

    first, second = sorted(app.get_windows(), key=lambda w: w.get_id())
    assert first.editor.get_text() == guide.text()
    assert not first.showing_welcome
    assert second.showing_welcome


def test_someone_who_already_used_presence_is_not_shown_it(app_factory,
                                                           monkeypatch):
    import presence.session as session
    from presence.window import MainWindow
    monkeypatch.setattr(MainWindow, "present", lambda self: None)
    session._update({"window_width": 1200})

    app = app_factory()
    app._on_activate(app)

    (win,) = app.get_windows()
    assert win.showing_welcome


def test_a_first_launch_with_a_file_keeps_the_guide_for_later(app_factory):
    import presence.session as session

    app_factory()                       # started: the guide is due

    assert _session()["guide_due"] is True
    session.save_window_state({})       # what the window writes
    assert session.take_guide_due() is True
    assert session.take_guide_due() is False


def test_it_opens_as_an_unsaved_deck(window):
    window.show_welcome()

    window._welcome.guide_button.emit("clicked")

    assert window.editor.get_text() == guide.text()
    assert window.documents.file_path is None
    assert not window.documents.modified
    assert len(window.get_application().get_windows()) == 1


def test_its_slides_are_drawn_at_once(window, monkeypatch):
    # An unsaved deck waits to be asked, which would leave the strip empty.
    built = []
    monkeypatch.setattr(window.builds, "trigger", lambda *_a: built.append(1))
    window.show_welcome()

    window.opening.guide()

    assert built == [1]


def test_from_a_deck_it_opens_in_a_window_of_its_own(window):
    window.editor.set_text("# Mine\n")

    window.lookup_action("guide").activate(None)

    assert window.editor.get_text() == "# Mine\n"
    others = [w for w in window.get_application().get_windows() if w is not window]
    assert [w.editor.get_text() for w in others] == [guide.text()]


def test_an_unsaved_deck_finds_the_guides_pictures(window):
    sources = window.converter._sources({}, None)

    verdict, path = sources.check("assets/harbour.jpg")

    assert verdict == "local"
    assert sources.is_file(path)


def test_an_unsaved_deck_may_still_use_a_picture_from_anywhere(window, tmp_path):
    picture = tmp_path / "mine.png"
    picture.write_bytes(b"x")

    assert window.converter._sources({}, None).check(str(picture))[0] == "local"


def test_a_saved_deck_does_not_see_them(window, tmp_path):
    sources = window.converter._sources({}, tmp_path)

    _verdict, path = sources.check("assets/harbour.jpg")

    assert not sources.is_file(path)
    assert sources.check(str(guide.FOLDER / "assets/harbour.jpg"))[0] != "local"


def test_saving_it_brings_its_pictures(window, tmp_path):
    window.opening.guide()
    window.editor.set_text(guide.text())

    window.documents.save_as_markdown(tmp_path / "mine.md")

    assert (tmp_path / "mine.md").read_text() == guide.text()
    assert ({p.name for p in (tmp_path / "assets").iterdir()}
            == {p.name for p in (guide.FOLDER / "assets").iterdir()})


def test_a_bundle_made_from_it_brings_only_what_is_used(tmp_path):
    pytest.importorskip("gi")
    from presence import pres_folder

    problems = pres_folder.fill(
        tmp_path, "# Mine\n\n![a boat](assets/boats.jpg)\n", None, None)

    assert problems == []
    assert [p.name for p in (tmp_path / "assets").iterdir()] == ["boats.jpg"]
