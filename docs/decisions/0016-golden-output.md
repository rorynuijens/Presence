# 0016 — Golden output instead of locked files

**Date:** 2026-12-17. **Status:** in force. Supersedes 0014. Phase 1 of
`docs/REFACTOR-PLAN.md`.

**Context.** The guard against an unintended change to what Presence produces
was a set of files made read-only on the maintainer's machine (0014). Git does
not store that mode, so the guard existed on one laptop and nowhere else: a
fresh clone, a cloud session or a contributor saw ordinary writable files.
And a lock protects source text, which is the wrong thing — a refactor is
supposed to change the text and leave the output alone.

**Decision.** `tests/golden/` defines current output; changing a snapshot
needs an explicit reason in the PR. Fifteen decks cover every layout and every
piece of slide syntax. For each, `tests/test_golden.py` compares the HTML,
the stylesheet, the page and fold of every slide and reveal step, the
warnings, and a small picture of every PDF page against what is committed.
`--update-golden` rewrites the snapshots and is never the default. CI runs
the whole suite, widget tests included, on every push and PR.

**Consequences.**
- The snapshots are pinned to the Liberation fonts committed in
  `tests/golden/fonts/` and to an empty set of installed themes, so they agree
  on every machine. Text is compared exactly; pictures within a tolerance.
- A refactor that leaves the output alone passes untouched. One that changes
  it fails, and the PR has to say which snapshots moved and why.
- What a lock still guarded and a snapshot does not — a test file being
  weakened to make a change pass — is now the review's job, as it is in any
  project.
- The files that were locked are ordinary files again. On the maintainer's
  machine they may still carry the old mode; nothing relies on it.
