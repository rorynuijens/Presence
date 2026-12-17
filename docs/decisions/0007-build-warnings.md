# 0007 — What a build says out loud

**Date:** 2026-09-01. **Status:** in force.

**Context.** Some failures look like design choices: an overflowing slide, a
picture whose path does not resolve, a picture the deck may not load, a theme
that is not installed. With automatic layout, a missing picture renders as a
gap the writer cannot tell from intent.

**Decision.** `slides/diagnostics.build_warnings()` writes one short sentence
per problem, from facts both engines record the same way. The CLI logs them to
stderr; the window shows them in a one-line banner.

**An uninstalled theme is a typo, not a refusal.** Both engines fall back and
say which theme they used. The CLI falls back to `light`, the window to the
app's own theme setting, so the two may pick different fallbacks; both say so.

**Consequences.** A new problem the slides cannot show belongs in
`diagnostics.py`, not in either frontend.
