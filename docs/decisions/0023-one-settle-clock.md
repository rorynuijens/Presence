# 0023 — One clock for typing

**Written down:** 2026-12-23, from `CLAUDE.md` (refactor Phase 8); decided earlier, as each part was built. **Status:** in force.

**Context.** A keystroke used to start five timers in two files. Two of them
raced, and a picture could push the strip back to words older than the ones on
screen.

**Decision.** `settle_clock.py` decides when a change is acted on, and nothing
else holds a timer for typing. The slide under the cursor is laid out after
`LIVE_MS`; the document counts as settled after `SETTLE_MS`. A picture goes to
the strip only if the strip's words come from the same text. Otherwise the
words are published first, or the picture is dropped, because a newer one is
already on its way.

**Consequences.**
- Whoever replaces the whole text says so with `document_replaced()`, and
  everything updates at once.
- There is no separate slide pane. The strip shows the live slide at the size
  its slider is set to. Thumbnails are drawn once at `THUMB_W`, twice the
  largest size, so moving the slider never renders the deck again.
- A slide is matched to its picture by content, not by position, so a moved
  slide keeps its picture and a changed one is marked out of date.
- The cursor is followed when it moves, not polled (1.13). While it rests,
  nothing runs and nothing scrolls the strip.
- The logo size slider is not typing. `PanelController` shows each step at once
  and builds when the slider rests (1.17).
- A keystroke re-tags only the lines it touched. The full pass runs when
  typing pauses.
