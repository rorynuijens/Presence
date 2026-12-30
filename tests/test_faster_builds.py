"""
test_faster_builds.py — 1.31: a build does again only what has changed.

*  A slide that looks the same keeps its picture (I58), and one that does not
   is always drawn, whatever it was that changed.
*  A photo goes into the PDF no larger than a 4K screen can show twice over
   (I59).
*  A build reads the deck once (I60).
"""

import io
import os
import time
from pathlib import Path

import pytest

pytest.importorskip("weasyprint")
pytest.importorskip("cairo")

from PIL import Image

from presence.model import parse_deck
from presence.slides import build, lighter
from presence.slides.build import build_deck
from presence.slides.render_context import AppDefaults, RenderContexts
from presence.slides.sources import SourcePolicy
from tests.in_process import InProcess


def make(text: str, folder: Path, **how):
    deck = parse_deck(text)
    look = RenderContexts().resolve(deck.meta, folder,
                                    AppDefaults("light", "16:9", None))
    return build_deck(deck, look, SourcePolicy(folder), str(folder),
                      worker=InProcess(), thumbnails=True, **how)


def photo(path: Path, size, colour="red", **how) -> Path:
    # Not of one colour, or there would be nothing to make smaller.
    image = Image.effect_noise((size[0] // 8, size[1] // 8), 60).resize(size)
    Image.merge("RGB", [image, image, Image.new("L", size, colour)]).save(path, **how)
    return path


@pytest.fixture
def drawn(monkeypatch):
    """Which slides had their picture drawn, in each build."""
    builds, real = [], build.render_thumbnails

    def render(pdf, n, pages, skip):
        builds.append([slide for slide in range(n) if slide not in skip])
        return real(pdf, n, pages, skip)
    monkeypatch.setattr(build, "render_thumbnails", render)
    return builds


def slides(*texts: str, css: str = "") -> str:
    head = "---\ncustom_css: own.css\n---\n\n" if css else ""
    return head + "\n\n---\n\n".join(texts)


# ── I58: only what looks different ───────────────────────────────────────────

FADED = "# Faded\n\n![x](a.png){background opacity50}\n\nWords"


def test_only_a_changed_slide_is_drawn_again(tmp_path, drawn):
    photo(tmp_path / "a.png", (400, 300))
    before = make(slides("# One", FADED, "# Three\n\n- a", FADED), tmp_path)
    text = slides("# One", FADED, "# Three\n\n- b", FADED)
    after = make(text, tmp_path, drawn=before.drawn)

    assert drawn == [[0, 1, 2, 3], [2]]
    assert after.thumbnails == make(text, tmp_path).thumbnails
    assert after.thumbnails[2] != before.thumbnails[2]


def test_more_or_fewer_things_before_a_slide_do_not_change_it(tmp_path, drawn):
    """WeasyPrint numbers groups and patterns through the whole document."""
    photo(tmp_path / "a.png", (400, 300))
    # Without a number on the slide, and nothing else that counts them.
    css = ".slide-number, .progress-bar-track { display: none !important }"
    (tmp_path / "own.css").write_text(css)
    before = make(slides("# One", FADED, "# Three", FADED, css=css), tmp_path)
    make(slides("# One\n\n![x](a.png){background opacity30}\n\nW",
                FADED, "# Three", FADED, css=css),
         tmp_path, drawn=before.drawn)
    assert drawn[1] == [0]


@pytest.mark.parametrize("change", ["picture", "stylesheet", "neighbours"])
def test_a_slide_with_the_same_words_that_looks_different_is_drawn(
        tmp_path, drawn, change):
    photo(tmp_path / "a.png", (400, 300), 10)
    css = ".slide:nth-of-type(even) { background: #234 !important }"
    (tmp_path / "own.css").write_text(css)
    texts = ["# One", "# Two\n\n![x](a.png)", "# Three"]
    before = make(slides(*texts, css=css), tmp_path)
    if change == "picture":
        photo(tmp_path / "a.png", (400, 300), 200)
        expected = [1]
    elif change == "stylesheet":
        (tmp_path / "own.css").write_text(css.replace("234", "432"))
        expected = [1]
    else:
        texts.insert(0, "# Zero")
        expected = [0, 1, 2, 3]
    text = slides(*texts, css=css)
    after = make(text, tmp_path, drawn=before.drawn)
    assert drawn[1] == expected
    assert after.thumbnails == make(text, tmp_path).thumbnails


def test_another_font_of_the_same_name_is_drawn(tmp_path, drawn):
    """The page says only what a font is called, and lays out the same."""
    import shutil
    from fontTools.ttLib import TTFont
    mine = tmp_path / "mine.ttf"
    shutil.copy(Path(__file__).parent / "golden/fonts/LiberationSans-Regular.ttf", mine)
    css = ("@font-face { font-family: Mine; src: url(mine.ttf) }"
           ".slide, .slide * { font-family: Mine !important }")
    (tmp_path / "own.css").write_text(css)
    before = make(slides("# One", css=css), tmp_path)
    font = TTFont(mine)
    font["glyf"]["O"].coordinates.scale((1, 0.5))       # a flatter O
    font.save(mine)
    after = make(slides("# One", css=css), tmp_path, drawn=before.drawn)
    assert drawn == [[0], [0]]
    assert after.thumbnails != before.thumbnails


def test_a_pdf_that_cannot_be_read_back_is_drawn_whole(tmp_path, drawn, monkeypatch):
    before = make(slides("# One", "# Two"), tmp_path)
    monkeypatch.setattr("presence.slides.page_prints._font_prints",
                        lambda _document: 1 / 0)
    after = make(slides("# One", "# Two"), tmp_path, drawn=before.drawn)
    assert drawn == [[0, 1], [0, 1]]
    assert after.thumbnails == before.thumbnails and after.drawn == {}


def test_a_picture_that_failed_is_tried_again(tmp_path, monkeypatch):
    from presence.slides import thumbnails_render

    def fail(*_args):
        raise MemoryError
    with monkeypatch.context() as broken:
        broken.setattr(thumbnails_render, "_render_page", fail)
        before = make("# One", tmp_path)
    assert thumbnails_render.is_placeholder(before.thumbnails[0])
    after = make("# One", tmp_path, drawn=before.drawn)
    assert not thumbnails_render.is_placeholder(after.thumbnails[0])


# ── I59: photos no larger than a screen can show ─────────────────────────────

@pytest.fixture
def made(monkeypatch):
    """The size each picture was made, in the order they were."""
    sizes, real = [], lighter.screen_copy

    def copy(data, box, **how):
        out = real(data, box, **how)
        if out is not None:
            sizes.append(Image.open(io.BytesIO(out[0])).size)
        return out
    monkeypatch.setattr(lighter, "screen_copy", copy)
    return sizes


GALLERY = "# Four\n\n" + "\n\n".join(["![x](a.jpg)"] * 4)


def test_a_large_photo_is_made_as_large_as_a_screen_needs(tmp_path, made):
    photo(tmp_path / "a.jpg", (6000, 4000), quality=90)
    before = (tmp_path / "a.jpg").read_bytes()
    built = make(GALLERY, tmp_path)

    [(width, height)] = made                # one file, however often shown
    assert width < 4800 and abs(width / height - 1.5) < 0.01
    assert len(built.pdf) < len(before)
    assert (tmp_path / "a.jpg").read_bytes() == before


def test_the_largest_place_a_photo_is_shown_counts(tmp_path, made):
    photo(tmp_path / "a.jpg", (6000, 4000), quality=90)
    make(GALLERY + "\n\n---\n\n![x](a.jpg)", tmp_path)
    assert made == []                       # filling the slide takes it all


def test_a_photo_that_fits_goes_in_as_it_is(tmp_path, made):
    data = photo(tmp_path / "a.jpg", (1600, 1000), quality=90).read_bytes()
    assert data[-2000:-10] in make(GALLERY, tmp_path).pdf
    assert made == []


def test_what_is_transparent_stays_so(tmp_path, made):
    noise = Image.effect_noise((750, 500), 60).resize((6000, 4000))
    Image.merge("RGBA", [noise] * 4).save(tmp_path / "a.png", compress_level=1)
    built = make(GALLERY.replace("a.jpg", "a.png"), tmp_path)
    assert len(made) == 1 and b"/SMask" in built.pdf


def test_a_deck_with_large_photos_is_better_than_none(tmp_path, monkeypatch):
    photo(tmp_path / "a.jpg", (1600, 1000), quality=90)
    monkeypatch.setattr(lighter, "_pictures_on", lambda _page: 1 / 0)
    assert make(GALLERY, tmp_path).pdf.startswith(b"%PDF")


def test_what_was_made_is_kept_for_the_next_build(tmp_path, made):
    photo(tmp_path / "a.jpg", (6000, 4000), quality=90)
    kept = tmp_path / "kept"
    first = make(GALLERY, tmp_path, keep_in=kept)
    assert len(made) == 1 and len(list(kept.iterdir())) == 1
    second = make(GALLERY, tmp_path, keep_in=kept, drawn=first.drawn)
    assert len(made) == 1 and second.drawn == first.drawn
    assert abs(len(second.pdf) - len(first.pdf)) < 100

    make("# No photos", tmp_path, keep_in=kept)
    assert list(kept.iterdir()) == []


# ── I60, and #89: the window's builds ────────────────────────────────────────

@pytest.fixture
def converter():
    pytest.importorskip("gi")
    from presence.converter import Converter
    made = Converter()
    yield made
    made.shut_down()


def _until(true, seconds=30) -> None:
    from gi.repository import GLib
    ends = time.monotonic() + seconds
    while not true() and time.monotonic() < ends:
        GLib.MainContext.default().iteration(False)
        time.sleep(0.005)
    assert true()


def test_a_build_reads_the_deck_once(tmp_path, monkeypatch, converter):
    import presence.converter as module
    read, landed = [], []
    monkeypatch.setattr(module, "parse_deck",
                        lambda text: (read.append(text), parse_deck(text))[1])
    converter.connect("conversion-complete", lambda *_: landed.append(1))
    text = "# One\n\n---\n\n# Two, read once"
    converter.convert(text, tmp_path, tmp_path / "talk.pdf")
    _until(lambda: landed)
    assert read.count(text) == 1            # windows of other tests read too
    assert [slide.title for slide in converter.deck.slides] == [
        "One", "Two, read once"]


@pytest.mark.parametrize("moment", ["before the page", "before the PDF", "after"])
def test_closing_during_a_build_leaves_nothing_behind(
        tmp_path, monkeypatch, converter, moment):
    import threading
    import presence.converter as module
    from presence import scratch
    real = module.write_build
    if moment == "before the page":
        lay_out = module.build_deck

        def closing_build(*args, **how):
            built = lay_out(*args, **how)
            converter.shut_down()
            return built
        monkeypatch.setattr(module, "build_deck", closing_build)
    else:
        def closing_write(*args):
            if moment == "before the PDF":
                converter.shut_down()
            where = real(*args)
            if moment == "after":
                converter.shut_down()
            return where
        monkeypatch.setattr(module, "write_build", closing_write)

    # A draft: its PDF goes to the cache as well.
    converter.convert("# Private", None, None)
    _until(lambda: threading.active_count() == 1 or not any(
        t.name.endswith("(_build)") for t in threading.enumerate()))
    assert list(scratch.cache_folder().iterdir()) == []


# ── #90: only ordinary files ─────────────────────────────────────────────────

def _read(path):
    from presence.slides.files import read_text
    return read_text(path)


def test_a_pipe_is_not_waited_for(tmp_path):
    from presence.slides.archive import open_zip
    from presence.slides.files import NotTextError
    pipe = tmp_path / "talk.md"
    os.mkfifo(pipe)
    with pytest.raises(NotTextError, match="not a text file"):
        _read(pipe)
    with pytest.raises(OSError, match="Not an ordinary file"):
        with open_zip(pipe):
            pass
    with pytest.raises(NotTextError):
        _read(Path("/dev/zero"))
    with pytest.raises(IsADirectoryError):
        _read(tmp_path)


def test_a_file_of_gigabytes_is_not_read_whole(tmp_path):
    import tracemalloc
    from presence.slides import limits
    from presence.slides.files import NotTextError
    huge = tmp_path / "talk.md"
    with huge.open("wb") as file:
        file.truncate(4 * 1024 ** 3)        # takes no room on the disk
    tracemalloc.start()
    try:
        with pytest.raises(NotTextError, match="larger than 50 MB"):
            _read(huge)
        assert tracemalloc.get_traced_memory()[1] < 3 * limits.TEXT_BYTES
    finally:
        tracemalloc.stop()


def test_the_command_line_still_reads_from_another_program(tmp_path):
    import threading
    from presence.slides.files import read_text
    pipe = tmp_path / "talk.md"
    os.mkfifo(pipe)
    writer = threading.Thread(target=pipe.write_text, args=("# Piped\n",))
    writer.start()
    assert read_text(pipe, piped=True)[0] == "# Piped\n"
    writer.join()


# ── #91: bundles are unpacked on the disk ────────────────────────────────────

def test_a_bundle_is_unpacked_in_the_cache_and_not_among_the_builds(converter):
    from presence import build_file, pres_folder, scratch
    folder = pres_folder.make_folder()
    assert folder.is_relative_to(scratch.cache_folder())
    build = converter._cache_file(".html").parent

    os.close(scratch._held.pop(folder))     # as after a crash
    build_file.clear_abandoned()            # it does not know about unsaved work
    assert folder.is_dir() and build.is_dir()
    pres_folder.clear_abandoned()
    assert not folder.exists() and build.is_dir()


def test_what_an_older_presence_left_in_tmp_is_cleared():
    pytest.importorskip("gi")
    from presence import pres_folder, scratch
    old = scratch.make(scratch.temp_folder())
    pres_folder.clear_abandoned()
    assert old.is_dir()                     # somebody still has it open
    os.close(scratch._held.pop(old))
    pres_folder.clear_abandoned()
    assert not old.exists()
