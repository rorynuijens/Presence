"""
A picture in a deck never reaches Ghostscript, whatever its name says.

Pillow chooses a reader from a file's first bytes, not its name. Its EPS
reader hands the file to Ghostscript, which runs it as a program, so a deck
from someone else could run code just by holding an EPS file named
``photo.png`` (GHSA-r543-q48m-4c9j). Two layers read pictures, and each is
held to it separately:

* **Presence's own reads** -- the shape check and the colour treatments --
  open a picture only as one of ``PICTURE_FORMATS``. These tests switch
  Pillow's Ghostscript back on first, because WeasyPrint 70 switches it off
  for the whole process on import, and the allowlist must not depend on
  something else having been imported first.
* **WeasyPrint** refuses EPS from 70.0 on. A full build, with Pillow left
  exactly as WeasyPrint set it, must not call Ghostscript.

A stand-in ``gs`` first on the path records every call to render.
"""

from __future__ import annotations

import importlib
import os
import stat
from pathlib import Path

import pytest
from PIL import EpsImagePlugin, Image, UnidentifiedImageError

from presence.slides import image_effects
from presence.slides.utils import PICTURE_FORMATS, image_aspect, open_picture

# The module, not the function of the same name that slides/__init__ exports.
convert_mod = importlib.import_module("presence.slides.convert")

# A real, harmless EPS: one line on a 100-point square.
EPS = (b"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 100 100\n"
       b"newpath 10 10 moveto 90 90 lineto stroke\nshowpage\n")


@pytest.fixture
def gs_log(tmp_path, monkeypatch) -> Path:
    """
    Put a stand-in `gs` first on the path; return the file it logs calls to.

    It answers ``--version`` as a real one would, because that is how Pillow
    decides whether Ghostscript is installed, and fails anything else.
    """
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "gs-calls"
    gs = bin_dir / "gs"
    gs.write_text('#!/bin/sh\n'
                  '[ "$1" = "--version" ] && { echo 10.05.0; exit 0; }\n'
                  f'echo "$@" >> "{log}"\nexit 1\n')
    gs.chmod(gs.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    return log


@pytest.fixture
def gs_enabled(gs_log, monkeypatch) -> Path:
    """The stand-in, with Pillow looking for Ghostscript afresh."""
    monkeypatch.setattr(EpsImagePlugin, "gs_binary", None)
    monkeypatch.setattr(EpsImagePlugin, "gs_windows_binary", None)
    return gs_log


@pytest.fixture
def disguised(tmp_path) -> Path:
    """A deck folder holding an EPS file named like a PNG."""
    deck = tmp_path / "deck"
    (deck / "assets").mkdir(parents=True)
    (deck / "assets" / "photo.png").write_bytes(EPS)
    return deck


# ── Presence's own reads ──────────────────────────────────────────────────────

def test_the_stand_in_would_catch_a_call(gs_enabled, disguised):
    """Pillow asked without the allowlist does call it, so these tests can fail."""
    with pytest.raises(Exception):      # the stand-in refuses to render
        Image.open(disguised / "assets" / "photo.png").load()
    assert gs_enabled.exists()


def test_open_picture_refuses_eps_whatever_its_name(disguised):
    with pytest.raises(UnidentifiedImageError):
        open_picture(str(disguised / "assets" / "photo.png"))


@pytest.mark.parametrize("fmt", PICTURE_FORMATS)
def test_open_picture_reads_every_allowed_format(tmp_path, fmt):
    path = tmp_path / f"p.{fmt.lower()}"
    Image.new("RGB", (8, 4), "red").save(path, format=fmt)
    with open_picture(str(path)) as img:
        assert img.size == (8, 4)


def test_a_disguised_picture_has_no_shape(gs_enabled, disguised):
    assert image_aspect("assets/photo.png", str(disguised)) is None
    assert not gs_enabled.exists()


@pytest.mark.parametrize("layout", [{"filter": "bw"},
                                    {"filter": "sepia", "tint": "navy"},
                                    {"filter": "blur", "blur": 4}])
def test_a_treatment_is_not_baked_from_a_disguised_picture(gs_enabled, disguised,
                                                         layout):
    image_effects._baked.cache_clear()
    src = image_effects.apply_img_effects("assets/photo.png", str(disguised), layout)
    assert src == "assets/photo.png"     # left as it was, not baked
    assert not gs_enabled.exists(), gs_enabled.read_text()


# ── WeasyPrint ────────────────────────────────────────────────────────────────

def test_weasyprint_switches_ghostscript_off():
    import weasyprint  # noqa: F401  (the switch happens on import)
    assert EpsImagePlugin.gs_binary is False


@pytest.mark.parametrize("tag", ["![a photo](assets/photo.png)",
                                 "![a photo](assets/photo.png){bw}",
                                 "![a photo](assets/photo.png){sepia tint-navy}"])
def test_building_a_deck_never_calls_ghostscript(gs_log, disguised, tag):
    md = disguised / "talk.md"
    md.write_text(f"# Pictures\n\nWords beside it.\n\n{tag}\n", encoding="utf-8")
    convert_mod.convert(md, disguised / "talk.pdf", None, None, None, False)
    assert (disguised / "talk.pdf").exists()
    assert not gs_log.exists(), gs_log.read_text()
