"""
content.py — What a slide is made of, and the markup the arrangements share.
"""

import html
from dataclasses import dataclass, field, replace
from urllib.parse import quote, urlparse

from ..chart_parts import Room, Words
from ..css_chart import GAP
from ..image_effects import apply_img_effects
from ..layout import LayoutPlan
from ..renderer import COLUMN, render_slide_content, two_columns
from ..splitter import right_column_start, split_two_columns
from ..utils import logo_img_tag, progress_bar_html
from ..web import is_web

# Schemes that must never appear in an <img src> attribute.
_UNSAFE_IMG_SCHEMES = frozenset(("javascript", "vbscript"))


@dataclass(frozen=True)
class SlideContent:
    """One slide, ready to be written out."""

    #: Its Markdown, with pictures, markers and directives already taken out.
    markdown: str
    images:   list[dict]
    plan:     LayoutPlan
    #: "3 / 12", as two numbers.
    page_num: int
    total:    int
    logo_b64: str | None = None
    #: The deck's settings, which a cover shows the author and date from.
    meta:     dict = field(default_factory=dict)
    #: "dark" or "light" for a slide that asked for one.
    theme:    str = ""
    width:    int = 1280
    height:   int = 720
    #: The folder relative picture addresses are read from.
    base_url: str | None = None
    #: The document line the slide starts on, stamped on every block.
    line_offset: int | None = None
    #: What charts are drawn in, from the deck's stylesheet.
    colours:  tuple[str, ...] = ()
    #: How much room the theme's words leave them.
    measures: Words = Words()

    def room(self, share: float = 1.0) -> Room:
        """What a chart in *share* of the slide's width has to be drawn in."""
        room = Room(int(self.width * 0.84 * share), self.height,
                    colours=self.colours, words=self.measures)
        if self.images and share < 1:   # css_chart.py keeps this much clear
            room = replace(room, width=room.width - GAP * room.font)
        return room

    def words(self, share: float = 1.0) -> str:
        """
        The slide's text as HTML, in two columns when it has a ``|||``.

        *share* is how much of the slide's width there is for it.
        """
        cols = split_two_columns(self.markdown)
        if not cols:
            # Only words with the whole slide to themselves can make room
            # for a chart beside them.
            return render_slide_content(
                self.markdown, self.line_offset, self.room(share), self.lang,
                beside=not self.images and not self.plan.kind == "title")
        # The right column starts after the ||| line, so its blocks are
        # numbered from there rather than claiming the left column's lines.
        right_offset = None
        marker = right_column_start(self.markdown)
        if self.line_offset is not None and cols[1] and marker is not None:
            right_offset = self.line_offset + self.markdown.count("\n", 0, marker)
        left, right = (
            render_slide_content(words, offset, self.room(COLUMN * share), self.lang)
            for words, offset in zip(cols, (self.line_offset, right_offset)))
        return two_columns(left, right)

    @property
    def lang(self) -> str:
        """The deck's language, as its settings name it."""
        return str(self.meta.get("lang") or "")

    def theme_attr(self) -> str:
        """The attribute for a slide that asked to be dark or light."""
        if self.theme in ("dark", "light"):
            return f' data-p-theme="{self.theme}"'
        return ""

    def number(self) -> str:
        return f'<div class="slide-number">{self.page_num} / {self.total}</div>'

    def progress(self) -> str:
        return progress_bar_html(self.page_num, self.total)

    def logo(self) -> str:
        return logo_img_tag(self.logo_b64)

    def picture_src(self, src: str, layout: dict) -> str:
        """*src* with its colour treatment, ready to go inside src="…"."""
        # Twice the slide, so it stays sharp on a dense or a large screen.
        treated = apply_img_effects(safe_src(src), self.base_url, layout,
                                    (self.width * 2, self.height * 2))
        # A web address is one already, with its own ? and %20 in it.
        safe = "/:?#[]@!$&'()*+,;=~%" if is_web(treated) else "+/=:;,"
        return html.escape(quote(treated, safe=safe))


def safe_src(src: str) -> str:
    """*src*, or nothing for a javascript: or vbscript: address."""
    return "" if urlparse(src).scheme.lower() in _UNSAFE_IMG_SCHEMES else src


def alt(image: dict) -> str:
    """The picture's description, ready to go inside alt="…"."""
    return html.escape(image.get("alt") or "", quote=True)


def fit_attr(layout: dict) -> str:
    """How the picture fills its box, when it is not the usual cropping."""
    fit = layout.get("fit", "cover")
    return f' data-img-fit="{html.escape(fit)}"' if fit != "cover" else ""


def focal_attr(layout: dict) -> str:
    """
    Which edge the picture keeps to, when it is not the middle.

    Alignment applies under both fits, and under ``contain`` all four
    directions always work.  Cropping anchors the crop; letterboxing puts the
    picture against that edge of its box.
    """
    focal = layout.get("focal", "focal-center")
    return (f' data-img-focal="{html.escape(focal)}"'
            if focal != "focal-center" else "")


def opacity_var(layout: dict) -> str:
    """
    How faded the picture is, as a measurement for the stylesheet.

    Written as a declaration it would outrank every selector, which is the
    one thing a theme must be able to disagree with — and it is on the
    reserved list test_layout_attrs.py enforces.
    """
    opacity = layout.get("opacity", 100)
    return f"--p-img-opacity:{opacity / 100:.2f};" if opacity < 100 else ""


def style_attr(declarations: str) -> str:
    """A style attribute for *declarations*, or nothing when empty."""
    return f' style="{declarations}"' if declarations else ""
