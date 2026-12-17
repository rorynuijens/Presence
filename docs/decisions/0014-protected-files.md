# 0014 — Protected files

**Date:** 2026-07-31. **Status:** Superseded by 0016 (2026-12-17). Kept for
the history: the guard that replaced it is a test, and travels with the repo.

**Context.** A set of files was made read-only (mode `444`) on the maintainer's
machine, deliberately. **Git does not store that mode**, so in a fresh clone,
including any cloud environment, these files are ordinary writable files.

**Decision.** Treat them as locked wherever the code is checked out. Ask the
maintainer before editing one, and offer the alternatives (design around it,
or a new module) next to unlocking.

Still protected:
- `src/presence/slides/splitter.py`
- `src/presence/slides/themes.py`
- `src/presence/app_utils.py`, `src/presence/app_logging.py`
- `src/presence/__init__.py`, `src/presence/__main__.py`
- `tests/test_slides.py`, `tests/test_css.py`, `tests/test_session.py` (so
  new tests go in new files)

Unlocked on request: `theme_editor.py` (2026-09-01), `application.py` and
`slides/cli.py` (2026-10-09).

**Consequences.** Tests can still exercise a protected file by mutating a copy
of `src` and running `pytest -o pythonpath=<copy>`. The `-o` is essential:
`pyproject.toml` puts `src` first on `sys.path`, which beats `PYTHONPATH`.
