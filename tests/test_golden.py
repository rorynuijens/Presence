"""
What Presence produces today, deck by deck.

``tests/golden/decks/`` holds a set of decks that between them use every
layout and every piece of slide syntax.  ``tests/golden/render.py`` builds
each one the way ``presence-cli`` does, and these tests compare what came out
against ``tests/golden/expected/``:

* the HTML the build lays out and the stylesheet it uses, exactly;
* which page every slide and reveal step landed on, where the folds fall,
  which slides overflowed, and the warnings — exactly;
* each page of the PDF as a small picture, within a tolerance, because a
  different Cairo or FreeType can move a pixel without anything having
  changed that a reader could see.

A refactor must leave all of it alone.  When a change *means* to alter the
output, regenerate the snapshots and say why in the PR:

    python -m pytest tests/test_golden.py --update-golden
"""

from __future__ import annotations

import io
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

GOLDEN   = Path(__file__).parent / "golden"
DECKS    = GOLDEN / "decks"
EXPECTED = GOLDEN / "expected"
NAMES    = sorted(p.stem for p in DECKS.glob("*.md"))

# A pixel counts as changed when any channel moved by more than this...
PIXEL_THRESHOLD = 48
# ...and a page fails when more than this share of its pixels changed.
# A reflowed line, a moved picture or a different colour is far more.
MAX_CHANGED = 0.005

pytest.importorskip("weasyprint")
Image = pytest.importorskip("PIL.Image")
ImageChops = pytest.importorskip("PIL.ImageChops")


@pytest.fixture(scope="module")
def rendered(request, tmp_path_factory) -> Path:
    """Every golden deck, rendered once, in a process of its own."""
    out = tmp_path_factory.mktemp("golden")
    result = subprocess.run(
        [sys.executable, str(GOLDEN / "render.py"), str(out)],
        capture_output=True, text=True, timeout=600)
    assert result.returncode == 0, result.stderr
    if request.config.getoption("--update-golden"):
        if EXPECTED.exists():
            shutil.rmtree(EXPECTED)
        shutil.copytree(out, EXPECTED)
    return out


def _files(folder: Path, pattern: str) -> list[str]:
    return sorted(p.name for p in folder.glob(pattern))


def test_every_deck_has_a_snapshot(rendered):
    """A deck added without its snapshot would be compared against nothing."""
    assert sorted(p.name for p in EXPECTED.iterdir() if p.is_dir()) == NAMES


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("kind", ["page.html", "style.css", "pages.json"])
def test_text_output_is_unchanged(rendered, name, kind):
    actual   = (rendered / name / kind).read_text(encoding="utf-8")
    expected = (EXPECTED / name / kind).read_text(encoding="utf-8")
    if kind == "pages.json":
        # Compared as data, so a failure says which slide moved.
        assert json.loads(actual) == json.loads(expected)
    else:
        assert actual == expected, (
            f"{name}/{kind} changed. If that is intended, run with "
            "--update-golden and say why in the PR.")


@pytest.mark.parametrize("name", NAMES)
def test_pages_look_the_same(rendered, name, tmp_path):
    if (rendered / name / "no-raster").exists():
        pytest.skip("Poppler and Cairo are needed to draw the pages")
    actual_pages = _files(rendered / name, "page-*.png")
    assert actual_pages == _files(EXPECTED / name, "page-*.png")

    for page in actual_pages:
        actual   = Image.open(rendered / name / page).convert("RGB")
        expected = Image.open(EXPECTED / name / page).convert("RGB")
        assert actual.size == expected.size, f"{name}/{page} changed size"
        diff = ImageChops.difference(actual, expected)
        # The largest channel difference per pixel, as one greyscale band.
        worst = Image.eval(diff.split()[0], lambda v: v)
        for band in diff.split()[1:]:
            worst = ImageChops.lighter(worst, band)
        changed = sum(worst.point(lambda v: 255 if v > PIXEL_THRESHOLD else 0)
                      .histogram()[255:])
        share = changed / (actual.width * actual.height)
        if share > MAX_CHANGED:
            failed = tmp_path / name
            failed.mkdir(parents=True, exist_ok=True)
            actual.save(failed / f"actual-{page}")
            expected.save(failed / f"expected-{page}")
            diff.point(lambda v: min(255, v * 4)).save(failed / f"diff-{page}")
            pytest.fail(f"{name}/{page}: {share:.1%} of pixels changed; "
                        f"see {failed}")


def test_retired_tokens_are_still_inert(rendered):
    """
    The old alt-text tokens are parsed and ignored.  The two decks differ
    only in the tokens, and the alt text reaches the page as a description
    with the tokens left out, so the two pages must be identical.
    """
    tokened   = (rendered / "12-retired-tokens" / "page.html").read_text()
    untokened = (rendered / "13-untokened-twin" / "page.html").read_text()
    assert tokened == untokened
