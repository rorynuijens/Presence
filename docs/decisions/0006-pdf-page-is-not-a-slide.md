# 0006 — A PDF page is not a slide

**Date:** 2026-09-01. **Status:** in force.

**Context.** WeasyPrint splits a block that does not fit across pages instead
of clipping it, so a slide with too much text produces continuation pages. No
CSS stops it: `overflow: clip`, `break-inside: avoid`, `page-break-inside:
avoid` and `max-height` wrappers were all tried.

**Decision.** The build writes the PDF from the slides' first pages only
(`pagination.slide_pages_pdf()`), and returns the page numbering inside the
file it wrote. Everything that indexes into the PDF goes through that
numbering (`slide_info["page_index"]`) rather than assuming the trim worked.

**Two overflow signals, and neither implies the other.**
- `measure_folds()`: a block crosses the slide's text area.
- `fragmented_slides()`: the slide needed a second page.
- A long paragraph trips both. A long list trips only the second, because it
  breaks cleanly between items. The warning uses both.
