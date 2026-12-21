# 0018 — No maths rendering

**Date:** 2026-12-21. **Status:** in force. Removes the Maths feature from
v1.8 in `docs/ROADMAP.md`.

**Context.** v1.8 planned `$…$` and `$$…$$` rendered offline to SVG with
matplotlib's mathtext. Mathtext draws with matplotlib's own font machinery,
which needs numpy, and the GNOME 50 runtime ships neither. Measured for Python
3.13, the Flatpak would gain about 88 MB installed — matplotlib 26 MB, numpy
53 MB (23 MB of it OpenBLAS), and about 9 MB of smaller dependencies — against
89 MB for the whole app today, and an update would download about 27 MB more.
Pillow, fontTools and packaging are already shipped.

**Decision.** Presence does not render maths. The feature was dropped rather
than rebuilt on a lighter library: a smaller candidate (ziamath, LaTeX to SVG
in pure Python) was suggested and deliberately not pursued.

**Consequences.**
- `$` stays ordinary text, as it always has. A formula can still go on a slide
  as inline code or as a picture.
- Proposing maths again means a new note that answers the size, not a
  different library slipped into a release.
