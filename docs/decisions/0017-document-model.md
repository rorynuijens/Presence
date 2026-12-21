# 0017 — The document is read once, by the model

**Date:** 2026-12-21. **Status:** in force. Phase 2 of
`docs/REFACTOR-PLAN.md`.

**Context.** Every part of the app that needed to know about the slides split
the document for itself: the build, the strip, the word count, the inspector,
the exporter, the slide moves and the editor's bands. They did not all split
it the same way. The editor's bands took any `-{3,}` line as a divider and did
not know about code fences, so a `---` in a code block drew a band the strip
did not have (#17). Slide offsets were found by searching for each slide's
text, which lands on the first place the same words appear, such as the
settings block (#15). The strip's drag and add-slide button split the deck and
joined it back with a fixed separator, rewriting every gap in the document to
move one slide (#18).

**Decision.** `presence.model.parse_deck(text)` reads a document into an
immutable `Deck`: its settings and its `Slide`s, each knowing where it sits in
the text (span, first line, the divider above it) and what it says (script,
pictures, steps, title, timing). Everything else asks a deck. The model has no
GTK import, and a test keeps it that way.

**Consequences.**
- A slide's position comes from the split itself, never from a search.
- `SettleClock` publishes one `Deck` per settled text, and the strip, the
  inspector and the word count all read that one.
- `slides/html.deck_to_html()` renders a `Deck`. `slides/css.build_css()` does
  not take one: the stylesheet depends on the theme and the page size, which
  the render context resolves from the deck's settings *and* the app's own,
  and hiding the second input behind a deck would misstate what it reads.
- Slide moves, drags and inserts edit one range of the text, from the model's
  spans; the separators the writer typed stay where they are.
- The editor reads the model on every keystroke, so the cheap part (settings
  and spans) is computed up front and each slide's reading is remembered by
  its text. A keystroke on a 300-slide deck costs about 1.3 ms, against
  2.65 ms in 1.6.
