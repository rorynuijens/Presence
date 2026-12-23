"""Where each slide of a laid-out document starts, as the build reads it."""

from presence.slides.pagination import step_page_indices


def first_pages(document, n_slides: int) -> list[int]:
    """The page each slide starts on: the page of its first step."""
    return [steps[0] for steps in step_page_indices(document, n_slides)]
