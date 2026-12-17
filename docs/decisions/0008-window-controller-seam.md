# 0008 — The window–controller seam is enforced by tests, not a type checker

**Date:** 2026-09-01. **Status:** in force.

**Context.** `MainWindow` was the god object: the controllers reached into 47
of its private names.

**Decision.**
- State lives with the class that changes it; the window asks.
- Each controller declares a `Protocol` for the window it needs (`BuildHost`,
  `DocumentHost`, `ExportHost`, `ClockHost`).
- `tests/test_host_protocols.py` checks both directions: the window provides
  every promised name, and a controller reaches for nothing undeclared.

**Why not mypy.** PyGObject ships no type stubs, so `MainWindow`'s base class is
`Any` and satisfies every Protocol without being checked. This was proved by
adding a bogus member and getting no error. mypy is not a project dependency.

**Consequences.**
- `grep -ho "win\._[a-z_]*"` across the controllers must return nothing.
- A few one-line window methods look deletable and are not: `_on_save`,
  `_on_save_as`, `_on_open` and `_on_open_pdf_clicked` absorb the
  `(action, parameter)` arguments a `Gio.SimpleAction` passes.
