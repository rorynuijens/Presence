# 0024 — A build reads the text on screen

**Written down:** 2026-12-23, from `CLAUDE.md` (refactor Phase 8); decided earlier, as each part was built. **Status:** in force.

**Context.** The converter used to take a path, so every build first wrote the
editor's text over the file. Pressing Present saved the writer's edits without
asking. A build also left an HTML file beside the PDF, over any file of that
name.

**Decision.** `converter.convert()` takes the text and the folder its pictures
are relative to. A build writes the PDF and nothing else beside it. An unsaved
deck builds to the cache.

**A build only ever replaces a build** (1.16, `build_file.py`). Opening
`report.md` used to write over a `report.pdf` that Presence never made, and an
exported PDF went on changing with every later build. A build now ends its PDF
with a mark, a comment after the end of the file, and writes only over a file
that still ends with it. Otherwise it goes to the cache, and the writer is told
once. An export is a copy without the mark, so it stays as it was sent. A PDF
from before 1.16 has no mark and may be one that was sent, so it is left alone
too; deleting it lets builds go beside the deck again. In a bundle's working
folder the PDF is always a build's.

**Saving does not build.** A build runs when a document is opened, when it is
asked for, and before anything that needs the result. "Convert on save" is a
setting, off unless chosen. Nothing is greyed out while waiting: the button
that was pressed shows a spinner.

**Two verbs.** Save writes the Markdown. Export writes something for someone
else. The build between them shows only in the header chip.

**Consequences.**
- An action that waits for a build waits for the newest one asked for, and is
  released on failure as well as on success.
- The folder for pictures is the Markdown's, never the output's.
- A build belongs to the document it was started for (1.16). Opening another one
  forgets what was built and lets go of what was waiting; a build of the first
  that lands later is ignored (`document_opened()`).
- An export may be written over the built PDF, so whoever wants the build checks
  that it still is one, and builds again if not.
- A finished build gives its memory back (`memory.release_unused()`), after
  the laid-out document is out of scope. Without that, forty rebuilds of one
  small deck reached about 530 MB; with it, about 295.
- The live preview keeps its parsed stylesheet, screen-sized pictures and
  finished frames (`slides/live.py`, 0001). The build keeps none of them.
