# 0007 — What a build says out loud

**Date:** 2026-09-01. **Status:** in force.

**Context.** Some failures look like design choices: an overflowing slide, a
picture whose path does not resolve, a picture the deck may not load, a theme
that is not installed. With automatic layout, a missing picture renders as a
gap the writer cannot tell from intent.

**Decision.** `slides/diagnostics.build_warnings()` writes one short sentence
per problem, from facts both engines record the same way. The CLI logs them to
stderr; the window counts them in a banner.

**The window has a list** (1.15). All the sentences used to be joined into one
banner line, which nobody could read past the second. `build_problems()` makes
the same sentences a slide at a time, so each row in the list can go to its
slide; the command line keeps one sentence per kind. One set of functions
writes both, so they cannot come to disagree.

**A setting that cannot be used is a typo, not a refusal.** An uninstalled
theme, an unknown ratio, a missing logo or stylesheet: the deck is built
without it, and the build says so. `slides/render_context.py` works this out
for the window and the CLI (1.13); before that each had its own copy, and
`ratio: 21:9` was silently 16:9 in one and an error in the other. The fallback
is the caller's default, which is the app's own setting in the window and
`light` and `16:9` in the CLI.

**A settings block that cannot be read names its line** (1.13). It stays in the
deck as a slide, because nothing the writer typed is dropped.

**A damaged picture is named** (1.17). WeasyPrint copies a PNG or JPEG into the
PDF as it is, so one that was cut off comes out half black or half empty without
an error. `utils.picture_damaged()` adds up a PNG's parts and looks for the mark
that ends a JPEG, once per version of a file. Anything WeasyPrint itself cannot
use is named too.

**An export says it too** (1.20). The banner is about the document; the message
about an exported file counts the same problems and opens the same list, since
somebody else is about to see them. The script export does not: it has only
words in it.

**Consequences.** A new problem the slides cannot show belongs in
`diagnostics.py`, not in either frontend.
