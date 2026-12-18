# 0013 — The 1.x release train

**Date:** 2026-09-23. **Status:** in force. The schedule itself is in
[`../ROADMAP.md`](../ROADMAP.md).

**Decision.**
- Ten releases, v1.1 to v1.10, one every two weeks.
- Each ships **two features and three fixes**. The fixes came from reading the
  whole codebase for security, dead code, efficiency and legibility.
- Security and data-loss fixes go first.
- **Fix numbers are permanent.** A dropped fix keeps its number; an added one
  gets a suffix (#12a).

**Comment standard.** When a fix touches a function, its comments are rewritten
to say what the code does and why, in plain sentences, one idea each. History
("this used to…", issue numbers) goes in the commit message, not the comment.
A comment that no longer matches the code is a bug.

**Done means done.**
- Each fix gets a test, in a new file, that fails without the fix. This is
  checked by reverting the fix in a copy of `src` and running
  `pytest -o pythonpath=<copy>`.
- Visual changes are screenshotted under a headless compositor and looked at.
- The commit message carries the reasoning, the metainfo gets a release note,
  and the release is tagged `v1.x`.

**Later decisions.**
- 2026-12-17: the train runs about six weeks late, and is **not replanned**.
- 2026-12-17: fixes #15, #17, #18, #26 and #27 dropped in favour of the
  refactor plan; Ctrl+Q unsaved-changes bug added to v1.4 as #12a.
- 2026-12-18: monitor-hotplug cleanup added to v1.6 as #16a.
- 2026-12-18: nine findings from the 1.6 work and the backlog scheduled as
  fixes #19a, #21a, #21b, #24a, #24b, #25a, #25b, #28a and #28b, grouped by
  what each release already touches. Two stay in "Found, not scheduled": the
  empty-line quirk (refactor Phase 2) and the libspelling check (before
  tagging v1.6.0).
