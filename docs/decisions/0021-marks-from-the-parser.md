# 0021 — Presence's marks are read by the Markdown parser

**Date:** 2026-12-23 (refactor Phase 6). **Status:** in force.

**Context.** `---`, `|||`, `^^^`, `+++`, pictures and `<!-- key: value -->`
were found with patterns run over the raw text. The code had its own idea of a
code fence, in three places, and it did not know about indented code, fences
inside lists or backticks. So an example of slide syntax inside a slide was
taken for the real thing: a picture tag in a code block left the block and
appeared on the slide.

**Decision.** `slides/syntax.py` holds the marks as markdown-it-py rules, and
everything asks it. `docs/SYNTAX.md` is the one description of the syntax.

- **The parser finds the marks; the text is still cut by hand.** A fold, a
  step and an editor band are line numbers, so what is rendered has to be the
  writer's text with pieces blanked out, not something written anew from
  tokens.
- **A deck is read one slide at a time.** Parsing a 300-slide deck takes about
  17 ms, too long for a keystroke. Lines that look like `---` say where a
  slide might end, the parser is asked about each piece, and every answer is
  remembered by its text. A keystroke then costs about 0.9 ms, against 0.7
  before.
- **The reading parser leaves out tables and underlined headings.** Both would
  claim a `---` for themselves. They hold no code, so nothing is lost.
- **`parse_image_layout()` is gone.** The old words in a picture's description
  are only recognised to leave them out of the alt text. A `--migrate` option
  to delete them from decks was considered and not built, because they do
  nothing.

**Consequences.** Decks that keep marks out of code read as they did; the
golden output did not change. What did change is listed in
`docs/REFACTOR-PLAN.md` under Phase 6.
