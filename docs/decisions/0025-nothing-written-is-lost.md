# 0025 — Nothing written is lost

**Written down:** 2026-12-23, from `CLAUDE.md` (refactor Phase 8); decided earlier, as each part was built. **Status:** in force.

**Decision.** Every way out of a document protects its words.

- **Saving can finish later.** A new document asks for a name first, so
  `save()`, `write_document()` and `save_as_dialog()` take `on_done`. Closing
  the window or replacing the text goes there.
- **A write is whole or not at all** (1.12). `slides/files.py` writes the new
  version beside the old one and swaps them. A save that did not reach the
  bundle has failed: the document stays unsaved and keeps its autosave.
  Every file Presence keeps is written this way (1.14); a test says so.
- **A bundle is packed on a thread** (1.14, `bundle_packer.py`). Until it is on
  the disk the document counts as unsaved, and closing waits for it. Words
  typed meanwhile stay unsaved. Whoever removes the working folder first calls
  `packer.finish()`, or files would be missing from the bundle. A bundle whose
  folder has not changed is not written.
- **A file keeps its form** (1.13). `files.read_text()` remembers the encoding,
  the byte order mark and the line endings, and a save writes them back. A file
  that is not Unicode is read as Windows-1252, which gives every byte back
  unchanged, and the writer is told. It becomes UTF-8 only when a new letter
  does not fit. A file with mixed line endings gets the one it uses most.
- **A document moves only when that worked** (1.12). Opening reads the new
  file before letting go of the old one, and a failed Save as stays where it
  was. Save as never replaces a picture that is already in the new folder.
- **Quitting asks.** Ctrl+Q closes the windows one at a time. A plain
  `Application.quit()` ends the app without asking any of them.
- **An export is waited for** (1.25, `unfinished.py`), and so is the build it
  waits for. Closing says which file is still being written and goes on by
  itself when that is done. If the export fails, the window stays to say why.
- **A name gets its ending added, never swapped** (1.25, `file_dialogs.py`):
  "Report v1.2" is a whole name. Every chooser is opened in that one module.
- **Discard does not clear "unsaved".** Only what follows does, so cancelling
  a file chooser leaves the words unsaved and closing asks again.
- **An autosave lives as long as its words are unsaved** (1.14). Saving and
  discarding both delete it, and so does choosing to keep the saved version.
  Closing that question without an answer keeps it. Autosaving says nothing
  unless it fails.
- **Every document is autosaved**, under its path, or under a token while it
  has no name. A recovered draft never replaces an open document. It can be
  restored, discarded or left for the next start. Files older than 30 days
  are removed. One that is not text says so and stays where it is (1.32).
- **Damaged settings are set aside** (1.32), as `session-damaged.json`, when
  the next change is saved. Settings that cannot be read at all are left
  alone, and nothing is saved over them.
- **Only what is surely out of use is cleared** (1.32), once per launch. A
  logo goes 30 days after it was last the app's. Rehearsal times go 30 days
  after they were last used, if the deck is gone and its folder is not. If
  the folder is gone too, it may be a disk that is not connected, so they
  stay for 400 days. Times are filed under a hash, so they now name their
  deck; older ones learn it when the deck is next opened.
- **Changes by other programs are noticed.** An unedited document takes the
  new version as one undoable step; an edited one gets a banner. Saving asks
  before it writes over such a change.
- **Settings are edited in place.** `set_frontmatter_value()` changes one
  value in the original text and keeps indents, quotes and line endings.
- **Moving a slide is one edit.** `slide_ops` replaces one range, so the
  writer's dividers stay as typed and Undo takes back one step.

**Bundles.** A `.pres` holds every file of its working folder, not only
`assets/`. Opening a plain file lets go of the bundle at once, and
`pack_pres()` packs only the bundle's own folder. Without both, a build once
packed a whole Downloads folder over a bundle until the disk was full (1.8.2).
