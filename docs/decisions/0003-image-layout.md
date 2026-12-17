# 0003 — Image layout is automatic by default, overridable per picture

**Date:** 2026-09-02 (reverses a rule set on 2026-08-26). **Status:** in force.

**Context.** On 2026-08-26 image layout became automatic only, and every
layout token was removed. The rule had been set while looking at duplicated
token-parsing code; the duplication was the problem, not the feature. On
2026-09-02 the maintainer asked for per-picture controls back.

**Decision.**
- `slides/layout.py` places every picture from the slide's own content.
- A writer can override that in an attribute block after the tag:
  `![a red barn](barn.jpg){background contain opacity70 sepia}`.
- Alt text stays a description, never a token string. The retired alt-text
  tokens are parsed and ignored, so old decks keep opening.
- `full` means the picture alone: the slide's text is not rendered. `background`
  fills behind the text.

**Consequences.** Three invariants keep this safe:
- An override is a layer over `AUTO_IMAGE_LAYOUT`, never a replacement. A
  picture with no block renders exactly as before.
- The block is stripped in place, so line counts never move (folds are line
  numbers).
- Colour goes into the pixels; arrangement stays a `data-*` attribute or a
  `--p-*` property (see 0005).

`slides/image_attrs.py` is the only code that reads or writes the block.
