"""
kinds — One module per arrangement a slide can have.

``layout.choose_layout()`` says which one a slide gets; :func:`render_slide`
hands the slide to the module that writes it.
"""

from collections.abc import Callable

from . import gallery, image, text, title, two_image
from .content import SlideContent

_RENDERERS: dict[str, Callable[[SlideContent], str]] = {
    "title":   title.render,
    "text":    text.render,
    "single":  image.render,
    "bleed":   image.render,
    "pair":    two_image.render,
    "gallery": gallery.render,
}


def render_slide(slide: SlideContent) -> str:
    """The HTML of *slide*, arranged the way its plan says."""
    return _RENDERERS[slide.plan.kind](slide)


__all__ = ["SlideContent", "render_slide"]
