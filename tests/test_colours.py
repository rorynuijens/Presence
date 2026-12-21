"""
test_colours.py — One answer to "is this a colour?" (#21).

The stylesheet's injection guard, the slide background's guard, the theme
editor's contrast check and Pillow's tint each had their own idea.  The
guards let through ``#abcde`` and any word at all, one allowed spaces and
the other did not, and the contrast check read only hex, so a theme written
with ``navy`` could not be graded — the manage list simply skipped its
warning.  Now everything asks ``slides/colours.py``, whose allowlist is
exactly what it can parse.
"""

import pytest

from presence.slides import colours
from presence.slides.css import _safe_colour
from presence.slides.html import _safe_bg

ACCEPTED = ["#abc", "#abcd", "#aabbcc", "#aabbccdd", "  #0a3d62 ", "navy",
            "RebeccaPurple", "transparent", "rgb(10, 20, 30)",
            "rgba(10,20,30,0.5)", "rgba(0, 0, 0, .25)", "rgba(1,2,3,1)"]
REFUSED = ["", "#", "#ab", "#abcde", "#abcdefg", "#aabbccd", "notacolour",
           "currentcolor", "inherit", "rgb(300, 0, 0)", "rgb(1,2)",
           "rgba(1,2,3,2)", "hsl(10, 20%, 30%)", "red; } body { display:none",
           "red }", "#fff;", "url(x)", None, 12]


@pytest.mark.parametrize("value", ACCEPTED)
def test_what_is_accepted_can_be_read(value):
    assert colours.parse(value) is not None
    assert colours.safe(value, "#123456") == value.strip()


@pytest.mark.parametrize("value", REFUSED)
def test_what_is_refused_falls_back(value):
    assert colours.parse(value) is None
    assert colours.safe(value, "#123456") == "#123456"


@pytest.mark.parametrize("value", ACCEPTED + REFUSED[:-2])
def test_the_stylesheet_and_the_slide_background_agree(value):
    # They are the same check now; before, " #fff " and "#abcde" split them.
    assert (_safe_colour(value, "#ffffff") == value.strip()) == \
        (_safe_bg(value) == value.strip()) == colours.is_colour(value)


def test_a_colour_reads_the_same_whichever_way_it_is_written():
    same = ["#000080", "navy", "NAVY", "rgb(0, 0, 128)",
            "rgba(0,0,128,1)", "#000080ff"]
    assert {colours.parse(v) for v in same} == {(0, 0, 128, 1.0)}


def test_every_named_colour_is_a_six_digit_hex():
    assert len(colours.NAMED) == 148
    assert all(colours.parse(v)[3] == 1.0 and len(v) == 7
               for v in colours.NAMED.values())


# ── Contrast ─────────────────────────────────────────────────────────────────

def test_contrast_reads_names_and_rgb_as_well_as_hex():
    assert colours.contrast_ratio("white", "black") == pytest.approx(21.0)
    assert colours.contrast_ratio("navy", "rgb(255,255,255)") == \
        pytest.approx(colours.contrast_ratio("#000080", "#ffffff"))


def test_a_see_through_colour_is_graded_over_what_is_under_it():
    # Half-black text on white is a mid grey, not black.
    half = colours.contrast_ratio("rgba(0,0,0,0.5)", "#ffffff")
    assert 1 < half < colours.contrast_ratio("#000000", "#ffffff")
    assert colours.contrast_ratio("#000", "transparent") == pytest.approx(21.0)


def test_contrast_refuses_what_is_not_a_colour():
    with pytest.raises(ValueError):
        colours.contrast_ratio("red; }", "#fff")


# ── The picker's round trip ──────────────────────────────────────────────────

@pytest.mark.parametrize("hex_value", ["#808080", "#7f7f7f", "#010203",
                                       "#fefdfc", "#0a3d62"])
def test_a_colour_survives_the_picker_unchanged(hex_value):
    r, g, b, _ = colours.parse(hex_value)
    assert colours.from_floats(r / 255, g / 255, b / 255) == hex_value


def test_the_editor_reads_named_colours_into_its_picker(gtk):
    from presence.theme_editor import _hex_to_rgba, _rgba_to_hex
    assert _rgba_to_hex(_hex_to_rgba("navy")) == "#000080"
    assert _rgba_to_hex(_hex_to_rgba("#808080")) == "#808080"
    assert _rgba_to_hex(_hex_to_rgba("nonsense")) == "#808080"


def test_the_manage_list_warns_about_a_theme_written_with_names(gtk):
    """
    The list's contrast warning used to be skipped for a theme whose accent
    was a colour name, because the old ratio could not read one.
    """
    from presence.slides.themes import Theme
    from presence import theme_manager_ui as tmu
    import inspect
    low = Theme(name="Dim", slug="dim", accent="silver", bg="white")
    assert tmu._contrast_ratio(low.accent, low.bg) < 4.5
    assert "_contrast_ratio(theme.accent, theme.bg)" in \
        inspect.getsource(tmu)


# ── Everything that writes a colour into a stylesheet asks ───────────────────

def test_the_swatches_never_write_a_theme_value_into_gtk_css_unchecked(gtk):
    from presence import theme_panel
    box = gtk.Box()
    theme_panel._apply_bg(box, "red; } * { color: transparent")
    assert "red; } * { color: transparent" not in theme_panel._bg_provider_cache
    assert "#808080" in theme_panel._bg_provider_cache


def test_a_tint_is_read_by_the_same_rules(tmp_path):
    from PIL import Image
    from presence.slides.html import _baked
    src = tmp_path / "white.png"
    Image.new("RGB", (8, 8), (255, 255, 255)).save(src)
    st = src.stat()

    def baked(tint):
        return _baked(str(src), st.st_mtime, st.st_size, None, 0, tint)

    assert baked("navy") == baked("#000080") == baked("rgb(0,0,128)")
    assert baked("navy") != baked(None)
    assert baked("notacolour") == baked(None)      # tints nothing
