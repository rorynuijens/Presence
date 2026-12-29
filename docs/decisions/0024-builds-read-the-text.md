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
asked for, and before anything that needs the result. "Rebuild on every save" is a
setting, off unless chosen. Nothing is greyed out while waiting: the button
that was pressed shows a spinner.

**Two verbs.** Save writes the Markdown. Export writes something for someone
else. The build between them shows only in the header chip.

**The same words can make another deck** (1.17). A build remembers its settings
and the state of every file it read or looked for: pictures, theme, logo and
stylesheet. Any of them changing makes it out of date, and the next export or
talk builds again. Only file dates and sizes are looked at, so the question is
cheap enough to ask at every pause; coming back to the window asks it too. A
picture from the web is not looked at again.

**What a crash leaves behind is cleared** (1.20). Unpacked bundles and builds in
the cache are the writer's work, and a window that crashed cannot remove them.
Each sits in a folder that its window keeps locked (`scratch.py`), and the next
start deletes the ones nobody has. A lock and not a process number, because
inside Flatpak every Presence has the same few. A working folder saved before
the newest autosave is kept until that is restored or discarded: a picture
pasted since the save is nowhere else. Folders from before 1.20 are not locked,
so those are left to the system, and the cache's to the old rule of a month.

**A photo in the PDF is as large as a screen can show** (1.31,
`slides/lighter.py`): what it needs where it is shown on a 4K screen, twice over,
so zooming in still works. It went in at the camera's size. It is done after the
layout, so nothing moves, and the original is not touched. What is made is kept
in the window's cache folder for the next build. Measured on 29 December:

| | 1.30 | 1.31 |
|---|---|---|
| Six photos of 24 megapixels, four of them in a gallery | 30.9 MB | 12.2 MB |
| Four of 48 megapixels, each beside text | 33.8 MB | 21.3 MB |
| Five of 24 megapixels, each beside text | 25.7 MB | 25.7 MB |
| Building 40 slides with ten photos again, one slide changed | 3.4 s | 1.3 s |
| The same for 120 slides | 4.9 s | 2.1 s |
| The first build of the four of 48 megapixels | 1.8 s | 2.7 s |

A photo cropped to half a slide is drawn as high as the slide, so one of 24
megapixels is no larger than twice what it needs, and stays as it is.

**Consequences.**
- An action that waits for a build waits for the newest one asked for, and is
  released on failure as well as on success. Everything that waits runs, in the
  order it was asked (1.17); there used to be room for one, and Present took the
  place of an export.
- `slides/build.py` is the one place a deck is laid out as a PDF, for the window
  and the command line (1.17).
- The folder for pictures is the Markdown's, never the output's.
- A build belongs to the document it was started for (1.16). Opening another one
  forgets what was built and lets go of what was waiting; a build of the first
  that lands later is ignored (`document_opened()`).
- An export may be written over the built PDF, so whoever wants the build checks
  that it still is one, and builds again if not.
- A build is laid out in a process of its own (1.24, 0033), which gives all its
  memory back by ending. What the window held of it, the page and the PDF, goes
  back with `memory.release_unused()`.
- A build can be stopped (1.24). Whatever waited for it is let go, as after one
  that failed, and nothing is said about it.
- The live preview keeps its parsed stylesheet, screen-sized pictures and
  finished frames (`slides/live.py`, 0001). The build keeps none of them.
- Only slides that look different get a new picture (1.31,
  `slides/page_prints.py`). They are told apart by the page WeasyPrint wrote,
  not by their text: a theme can colour or count a slide by its neighbours, and
  a picture or font can change under the same name.
- A bundle is unpacked in the cache too, in a folder of its own beside the builds
  (1.31). It was `/tmp`, which is memory on many systems, and a bundle may hold
  2 GB. The rules above for what a crash leaves are the same, and `/tmp` is still
  looked through for what an older Presence left.
- After a window has closed, its build can make no folder any more (1.31,
  `build_file.BuildFolder`).
