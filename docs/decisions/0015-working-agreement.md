# 0015 — How work is done

**Date:** 2026-07-31, refined since. **Status:** in force.

- **Plan when the work is large, then build the whole scope.** A plan is read
  and a scope picked ("do phases 1 and 2"); that scope is then built, tested,
  committed and shipped in one go, without progress checkpoints in between.
- **Verify by looking.** Visual changes are screenshotted and inspected. Many
  real bugs passed every test and only showed up in a screenshot.
- **When looking cannot settle it, ask the widget.** `widget.get_color()` beats
  arguing over whether a grey is "a bit light".
- **Prove compatibility.** Render before and after and compare byte for byte,
  rather than claiming nothing changed.
- **A redirection from the maintainer is the decision.** Implement it fully,
  and say plainly which earlier work it makes obsolete.
- **Report mistakes plainly, once.**
- **Changing a golden snapshot needs a reason in the PR** (0016).
- **Ask before** dropping a dependency,
  deleting a user-facing feature, or changing the file format or the Markdown
  syntax.
