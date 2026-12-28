# 0033 — Slides are drawn in a process that can be ended

**Date:** 2026-12-28 (1.24). **Status:** in force.

**Context.** A small deck could keep Presence busy for ever. An SVG of 1.4 KB
draws copies of copies of itself, and a long text that can break after every
letter takes the square of its length. Both ran on a thread, and a thread
cannot be stopped from outside. So there was no Stop, and no limit was
possible. The live picture of the slide being edited hung in the same way.

**Decision.** WeasyPrint and Poppler work on a deck in a process of its own
(`slides/worker.py`), for the window and the command line. Each build has one
and ends it. The live picture keeps one per window, with the caches of 0001 in
it. The page itself is still written in the window's process, where the
treated pictures are kept for the next build.

**Limits are on getting no further**, not on taking long. The process reports
each page, picture and web site it starts on. After 60 seconds of silence it is
ended, so a long deck is never cut off. Fifteen minutes is the limit in all,
for one that moves on for ever. All limits are in `slides/limits.py`.

**The slide is named by trying.** WeasyPrint counts pages, and a slide that
spills over makes that count run ahead. So each slide is laid out by itself,
without the web, starting where the count was. The first that takes 10 seconds
alone is the one.

**The header chip stops a build.** After three seconds it says what the build
is busy with, and shows a stop sign. Opening another document stops the build
of the one before.

**Measured** on 28 December with the guide, against 1.23:

| | 1.23 | 1.24 |
|---|---|---|
| One build | 1.4 s | 1.8 s |
| Memory after 8 builds, all processes | 269 MB | 205 MB |
| Longest pause of the window meanwhile | 52 ms | 39 ms |

The 0.4 seconds are Python starting. A process kept ready would save them,
and cost 45 MB for as long as the window is open.

**Consequences.**
- What goes to a worker and what comes back has to be picklable. What it logs
  is logged by the one who asked.
- It is this same Python, in the same sandbox, so 0009 holds.
  `tests/test_sandbox_escape.py` allows it in this one module.
- It is not a sandbox. What a deck may read is still `SourcePolicy`'s to say.
- It ends when the one who asked ends, also after a crash: its standard input
  closes.
- A test that looks inside a build uses `tests/in_process.py`.
- The pictures of themes are drawn in one too (1.25, #95), since a theme can
  come from anyone. The chooser and the manage page share a process, which ends
  after the last picture; the theme editor has one for as long as it is open. A
  picture that took more than 20 seconds is not tried again until the theme
  changes or Presence restarts, so the others do not wait for it twice. Drawing
  all 32 themes took 6.2 s instead of 6.9, and left the window at 48 MB instead
  of 115.
