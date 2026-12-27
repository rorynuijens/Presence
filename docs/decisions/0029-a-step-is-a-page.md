# 0029 — A reveal step is a page

**Written down:** 2026-12-23, from `CLAUDE.md` (refactor Phase 8); decided earlier, as each part was built. **Status:** in force.

**Decision.** A slide that reveals is laid out once and written out once per
step. What has not arrived yet carries `.not-yet`, which is
`visibility: hidden`: it keeps its place, and is not in the PDF's text.

**Why.** What is already on screen cannot move when the rest arrives, and the
fold and the overflow check say the same at every step.

**Consequences.**
- A `+++` line becomes an empty line, never nothing, because later line
  numbers must not change. Between two list items an empty line does change
  the list, which is why `reveal: lists` exists.
- Pictures arrive with the slide; only text waits.
- The PDF and HTML exports ask: every step, or each slide once (HTML since
  1.20). Images and the handout always show each slide once, complete. `page_index` is the page of the last step.
- Export PDF can also write one page per slide, as a separate render, so
  presenting keeps its steps.
- A theme may restyle `.not-yet`, for example to dim instead of hide.
