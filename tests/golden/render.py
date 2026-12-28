"""
Render every golden deck and write what came out, ready to compare.

Run by tests/test_golden.py in a subprocess of its own, because the fonts and
the theme folders have to be pinned before Pango and GLib start, and both read
their setup once per process.  It can also be run by hand:

    python tests/golden/render.py OUT_DIR [DECK ...]

Before anything is imported it points fontconfig at ``fonts/`` and nothing
else, and points the user and system data folders at an empty directory, so
the output depends on neither the fonts nor the themes this machine has.

For each deck ``decks/NAME.md`` it writes ``OUT_DIR/NAME/``:

* ``page.html``  — the HTML the build lays out, with paths made neutral;
* ``style.css``  — the stylesheet built from the theme;
* ``pages.json`` — which PDF page every slide and every reveal step is on,
  where each slide's fold falls, which slides overflowed, and the warnings
  the build printed;
* ``page-N.png`` — each page of the PDF, small, for a picture comparison,
  or a file ``no-raster`` where Poppler and Cairo are not installed.

It goes through ``slides.convert.convert()``, the same path ``presence-cli``
takes, and records what that function passes between its steps.
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
FONTS = HERE / "fonts"

_SCRATCH = Path(tempfile.mkdtemp(prefix="presence-golden-"))
(_SCRATCH / "empty").mkdir()
(_SCRATCH / "fonts.conf").write_text(f"""<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<fontconfig>
  <dir>{FONTS}</dir>
  <cachedir>{_SCRATCH / "fontcache"}</cachedir>
</fontconfig>
""", encoding="utf-8")
os.environ["FONTCONFIG_FILE"] = str(_SCRATCH / "fonts.conf")
os.environ["XDG_DATA_HOME"] = str(_SCRATCH / "empty")
os.environ["XDG_DATA_DIRS"] = str(_SCRATCH / "empty")

import base64
import hashlib
import io
import json
import logging
import re
import shutil

sys.path.insert(0, str(REPO / "src"))

from PIL import Image  # noqa: E402

import importlib  # noqa: E402

# The module, not the function of the same name that slides/__init__ exports.
build_mod = importlib.import_module("presence.slides.build")
convert_mod = importlib.import_module("presence.slides.convert")
from presence.slides.thumbnails_render import render_page_png  # noqa: E402

sys.path.insert(0, str(REPO))
from tests.in_process import InProcess  # noqa: E402

# What is recorded below is recorded in this process.
convert_mod.Worker = InProcess

DECKS = HERE / "decks"
# Small enough that 40-odd pages stay light in the repo, large enough that a
# misplaced picture or a reflowed paragraph shows up.
PNG_WIDTH = 320

_DATA_URI = re.compile(r"data:image/[a-z+]+;base64,([A-Za-z0-9+/=]+)")


def _neutral_data_uri(m: re.Match) -> str:
    """
    A data URI named after its pixels, not its bytes.

    A picture with a filter is re-encoded by Pillow and inlined.  The bytes
    of a PNG depend on the encoder's version; the pixels do not.  So the
    comparison is about what the picture shows.
    """
    try:
        img = Image.open(io.BytesIO(base64.b64decode(m.group(1))))
        img = img.convert("RGBA")
        digest = hashlib.sha256(img.tobytes() + repr(img.size).encode()).hexdigest()
    except Exception:
        digest = hashlib.sha256(m.group(1).encode()).hexdigest()
    return f"data:image;pixels={digest[:16]}"


def neutral(text: str) -> str:
    """Take out everything that depends on where the repo is checked out."""
    text = text.replace(DECKS.as_uri(), "<DECK>")
    text = text.replace(str(DECKS), "<DECK>")
    text = text.replace((REPO / "src").as_uri(), "<SRC>")
    text = text.replace(str(REPO / "src"), "<SRC>")
    return _DATA_URI.sub(_neutral_data_uri, text)


class _Recorder(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        if record.name.startswith("presence"):
            self.lines.append(neutral(record.getMessage()))


def render_deck(md: Path, out: Path) -> None:
    seen: dict = {}
    real_html = build_mod.deck_to_html
    real_page = build_mod.page_the_deck

    def record_html(deck, css, *args, **kwargs):
        html, slide_info = real_html(deck, css, *args, **kwargs)
        seen["css"], seen["html"] = css, html
        return html, slide_info

    def record_pages(document, n_slides):
        paged = real_page(document, n_slides)
        seen["paged"] = paged
        return paged

    build_mod.deck_to_html = record_html
    build_mod.page_the_deck = record_pages
    recorder = _Recorder()
    logging.getLogger("presence").addHandler(recorder)
    pdf_path = out / "deck.pdf"
    try:
        convert_mod.convert(md, pdf_path, None, None, None, False)
    finally:
        build_mod.deck_to_html = real_html
        build_mod.page_the_deck = real_page
        logging.getLogger("presence").removeHandler(recorder)

    paged = seen["paged"]
    # The stylesheet is inlined in the HTML; it is compared once, on its own.
    html = seen["html"].replace(seen["css"], "/* style.css */")
    (out / "page.html").write_text(neutral(html), encoding="utf-8")
    (out / "style.css").write_text(neutral(seen["css"]), encoding="utf-8")
    (out / "pages.json").write_text(json.dumps({
        "steps": paged.steps,
        "folds": paged.folds,
        "fragmented": paged.fragmented,
        "warnings": recorder.lines,
    }, indent=2) + "\n", encoding="utf-8")

    pdf = pdf_path.read_bytes()
    n_pages = sum(len(s) for s in paged.steps)
    for page in range(n_pages):
        png = render_page_png(pdf, page, PNG_WIDTH)
        if png is None:
            # The text snapshots still mean something without Poppler; the
            # test skips only the picture comparison.
            (out / "no-raster").write_text("Poppler or Cairo is missing\n")
            break
        # Re-encode through Pillow so the file depends on the pixels only.
        img = Image.open(io.BytesIO(png)).convert("RGB")
        img.save(out / f"page-{page + 1}.png", optimize=True)
    pdf_path.unlink()


def main(out_dir: str, only: list[str]) -> None:
    root = Path(out_dir)
    for md in sorted(DECKS.glob("*.md")):
        if only and md.stem not in only:
            continue
        out = root / md.stem
        out.mkdir(parents=True, exist_ok=True)
        render_deck(md, out)
        print(md.stem)
    shutil.rmtree(_SCRATCH, ignore_errors=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
