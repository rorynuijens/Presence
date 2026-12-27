# Release plan, 1.12 to 1.22

**Drawn up:** 23 December 2026, against `1e09f46`. **Status:** in progress;
1.12 to 1.21 have shipped. The four decisions in it were agreed the same day.

Eleven releases. **No new features.** Each release holds:

- **three improvements** to something Presence already does: *easier* to use,
  *clearer* to look at, *leaner* on the machine, or *reuse* of code that
  exists twice;
- **three bug fixes**, each about *security*, *memory*, *crashes*, *trust* or
  *fidelity*.

The bugs came from reading the source, then trying the suspects.
**Reproduced** means a script or a test window showed it on 23 December.
**Read** means the code says so and nobody has watched it happen; the first
step of such a fix is to reproduce it, and if that fails the fix is dropped.

Fixes carry on from the last train, at #31. Improvements are numbered I1 to
I33. Numbers are permanent.

| Release | Name | Improvements | Fixes |
|---|---|---|---|
| 1.12 | Safe on disk | Find bar, Save as, `--watch` | #31–#33 |
| 1.13 | Opens anything | Frontmatter errors, calmer strip, one set of settings | #34–#36 |
| 1.14 | Bundles | Faster saves, quiet recovery, one file writer | #37–#39 |
| 1.15 | Pictures | Warnings as a list, lighter filters, one way in | #40–#42 |
| 1.16 | The right PDF | Useful export messages, lighter image export, one export path | #43–#45 |
| 1.17 | What you see | Lighter strip, calmer rebuilds, one build | #46–#48 |
| 1.18 | On stage | Idle presenter, audience view comes back, translated | #49–#51 |
| 1.19 | Themes | True preview, real thumbnails, a choice stays with its deck | #52–#54 |
| 1.20 | Handing over | Lighter handout, reveal steps in HTML, exports mention problems | #55–#57, #61 |
| 1.21 | Writing | Formatting toggles, one way to add a slide, long decks | #58–#60 |
| 1.22 | Finish | Faster start, one table of keys, themes drawn when opened | #62–#64 |

---

## 1.12 — Safe on disk

Loss of work goes first. This release also carries the work already on `main`
since 1.11.0 (PRs #35 to #39).

**Improvements**
- **I1. A find bar that moves.** *Easier.* Next stays on the first match for
  ever (reproduced: four presses, same place), and reopening the bar shows the
  old word but searches for nothing. Next and Previous move, the bar says
  "2 of 7", and reopening searches again. `editor/find_bar.py:116`
- **I2. Save as asks once and brings the pictures.** *Easier.* Choosing an
  existing file is confirmed in the file dialog, then asked again as "changed
  by another program" (reproduced). A plain `.md` saved to another folder
  leaves its pictures behind; only a bundle takes them along.
  `document_controller.py:451`
- **I3. `presence-cli --watch` follows every save.** *Easier.* It listens for
  "modified" only, so it misses editors that replace the file, and it drops
  the second of two quick saves. It must ship with #33, because from then on
  Presence itself replaces the file. `slides/cli.py:188`

**Fixes**
- **#31 Opening a damaged `.pres` destroys the open one.** *Trust,
  reproduced.* The open bundle's working folder is deleted before the new file
  is read; after that, saving fails. Unpack first, let go second. Reload goes
  the same way. `document_controller.py:499`
- **#32 A bundle that could not be written is reported as saved.** *Trust,
  reproduced* in a read-only folder: the "•" goes, the autosave is deleted, and
  the file still holds the old text. `document_controller.py:383`
- **#33 Saving empties the file before writing it.** *Trust, read.* A full disk
  or a crash at that moment leaves a cut-off deck. Write beside it, then
  replace; the autosave too. Try it on the Flatpak's document portal.
  `document_controller.py:375`

## 1.13 — Opens anything

**Improvements**
- **I4. Say what is wrong in the frontmatter.** *Clearer.* One bad line, such
  as `title: a: b`, turns the whole block into a slide and drops the theme
  without a word. Name the line, in the window and the CLI.
  `slides/frontmatter.py:105`
- **I5. The strip stays where you scroll it.** *Easier, leaner.* The cursor is
  polled three times a second even when nothing happens, and each poll scrolls
  the strip back to the current slide. Follow the cursor when it moves.
  *(Found while building: the strip was asked to scroll but never did, not even
  to the cursor's slide. It does now, and a deck opens on its first slide.)*
  `settle_clock.py:283`
- **I6. One place works out theme, ratio, logo and stylesheet.** *Reuse.* The
  window and the CLI each have their own and disagree: `ratio: 21:9` is
  silently 16:9 in one, and "Unknown ratio '1269'" in the other.
  `render_context.py:59`, `slides/convert.py:55`

**Fixes**
- **#34 Text is not read and written exactly.** *Crash, fidelity,
  reproduced.* A file that is not UTF-8 raises and the window says nothing. A
  byte order mark hides all settings. Windows line endings are all rewritten
  on the first save. `document_controller.py:280`
- **#35 A setting can crash or flood the parser.** *Security, crash,
  reproduced.* `date: 2026-02-30` and `ratio: [16, 9]` raise, also halfway
  through typing them. Nested YAML references grow tenfold per level: six
  short lines made a 14 MB page. `slides/frontmatter.py:105`
- **#36 A damaged settings file stops Presence from starting.** *Crash,
  reproduced* with a `session.json` that holds a list. Also read each value on
  its own, so one bad one does not reset the rest. `session.py:381`

## 1.14 — Bundles

**Improvements**
- **I7. Saving a bundle does not hold up the window.** *Leaner.* The whole
  bundle is compressed again on the main thread, at every save and after every
  build (0.85 s for 60 MB of photos here). Pack in the background, store
  pictures as they are, and skip a bundle that has not changed.
  `pres_folder.py:62`
- **I8. Recovery that is quiet and remembers.** *Easier.* "Autosaved" appears
  every 30 seconds until you save, with or without new typing. And after
  Discard the autosave stays, so the next open offers it again (reproduced).
  `draft_recovery.py:57`, `window.py:330`
- **I9. One way to write a file.** *Reuse.* Settings, rehearsals, bundles,
  exports and theme files each write in their own way. All use the writer from
  #33.

**Fixes**
- **#37 A locked or unusual zip raises.** *Crash, reproduced* with a
  password-protected `.pres`: no message, and a folder left behind.
  `pres_folder.py:26`
- **#38 One very old file date makes a bundle impossible to save.** *Crash,
  reproduced* with a file dated 1970. Exporting a theme has the same flaw
  (read). `slides/bundle.py:34`, `theme_editor/dialog.py:542`
- **#39 The theme editor's preview goes online.** *Security, reproduced.* A
  `url(http://…)` in a theme's CSS is fetched when the theme is opened for
  editing, outside every rule in decision 0026. Block it now; I22 replaces the
  preview later. `theme_editor/preview.py:63`

## 1.15 — Pictures

**Improvements**
- **I10. Warnings as a list.** *Clearer.* All warnings are joined into one
  long banner line. Say how many there are, and list them in a dialog where a
  click goes to the slide. `build_coordinator.py:332`
- **I11. Filters at the size of the slide.** *Leaner.* A treated picture is
  worked out at the camera's full size, and up to 256 of them are kept in
  memory. Shrink first, and limit what is kept by size.
  `slides/image_effects.py:87`
- **I12. One way in for a picture.** *Reuse, clearer.* Choosing, dropping and
  pasting are three code paths, and the lists of accepted types differ: a WebP
  logo can be dropped but never shows (reproduced), and an unsupported file is
  dropped without a word. One path, one list, always a reason.
  `editor/pictures.py`, `theme_panel.py:239`, `slides/utils.py:39`

**Fixes**
- **#40 A small file can take a lot of memory.** *Security, memory, read.*
  Only Pillow's own limit applies, about 179 million pixels, or some 700 MB
  unpacked. Set our own limit and report the picture.
  `slides/utils.py:127`
- **#41 A deck can give itself permission to go online.** *Security, trust,
  read.* `remote_images: true` is in the deck, so a stranger's deck fetches the
  moment it opens. Ask once per deck, naming the sites, and fetch nothing
  before the answer. Addresses on this computer or the local network are
  refused even after a yes. Check the address a name resolves to, and check
  again after every redirect, or a public name could still lead inside.
  **Decided**, see below. `slides/sources.py:51`
- **#42 Phone photos turn on their side.** *Fidelity, reproduced.* A filter
  drops the photo's rotation, and the automatic layout measures the unrotated
  picture, so a portrait photo is placed as a landscape one.
  `slides/utils.py:148`, `slides/image_effects.py:102`

## 1.16 — The right PDF

**Improvements**
- **I13. Export messages you can act on.** *Easier.* "PDF exported" gets the
  toast button the app already has, to open the result or its folder. All five
  exports say it the same way. `export_controller.py`
- **I14. Image export one slide at a time.** *Leaner.* Every slide is drawn
  and held in memory before the first is written, on the main thread.
  `export_controller.py:327`
- **I15. One export path.** *Reuse.* Each export has its own thread, spinner
  and error handling. HTML catches only file errors, so any other leaves the
  spinner turning. `export_controller.py:287`

**Fixes**
- **#43 Opening a deck replaces the PDF beside it.** *Trust, reproduced.*
  Opening `report.md` overwrites `report.pdf`, even one Presence never made.
  **Decided**, see below. `build_coordinator.py:131`
- **#44 An exported PDF keeps changing.** *Trust, reproduced.* After Export
  PDF, every later build writes over the exported file, so the version you
  sent becomes your next draft. `export_controller.py:232`
- **#45 Opening a second deck during a build mixes them up.** *Fidelity,
  reproduced:* the first deck's PDF becomes the second's. If the second build
  then fails, later builds would write there (read).
  `build_coordinator.py:293`

## 1.17 — What you see

**Improvements**
- **I16. A lighter strip.** *Leaner.* Every slide keeps a decoded picture of
  about 2 MB, seen or not: some 200 MB for 100 slides, by calculation. Decode
  only the rows near the view. `slide_row.py:159`
- **I17. Calmer rebuilds.** *Leaner.* Each step of the logo size slider empties
  the preview's caches and builds the whole deck. Preview at once, build when
  the slider rests. `theme_panel.py:253`, `panel_controller.py:212`
- **I18. One build for the window and the CLI.** *Reuse.* Laying out, paging
  and collecting warnings is written twice. Builds on I6.
  `converter.py:339`, `slides/convert.py:156`

**Fixes**
- **#46 "Up to date" when it is not.** *Fidelity, reproduced.* Only the text is
  compared, so replacing a picture on disk leaves the old one in the talk and
  the exports. Count pictures, stylesheet, logo and theme too.
  `build_coordinator.py:215`
- **#47 Strikethrough prints its tildes.** *Fidelity, reproduced.* The editor's
  menu writes `~~text~~`, and the slide shows exactly that. **Decided**, see
  below. `slides/renderer.py:76` Shipped early, in 1.15.1. Its place went to a
  bug found while building 1.16: **Present drops an export that is waiting.**
  *Trust, reproduced.* Only one action could wait for a build, so the export
  never happened and nothing said so. `build_coordinator.py`
- **#48 A picture that cannot be read vanishes silently.** *Trust,
  reproduced* with a damaged PNG. The same goes for a logo that is too large
  and a missing `custom_css` (read). Add them to `diagnostics.py`. The logo and
  the stylesheet turned out to be named since 1.13; the picture was left.
  `slides/html.py:183`

## 1.18 — On stage

**Improvements**
- **I19. A presenter that rests.** *Leaner.* A callback runs on every frame for
  the whole talk, only to notice a resize. Measure CPU before and after, on
  battery. `presenter/presenter_window.py:177`
- **I20. The audience view comes back.** *Easier.* Closing it by accident hides
  it, and nothing in the presenter shows it again. The existing screen button
  should. `presenter/slideshow_window.py:367`
- **I21. A fully translated window.** *Clearer.* "ahead", "behind", "on this
  slide", the find bar's count and the "changed by another program" banner are
  still English in the Dutch window. The test that looks for this misses
  `set_text()`; teach it. `presenter/timer.py:188`

**Fixes**
- **#49 The talk keeps every slide in memory at full screen size.** *Memory,
  measured:* 158 MB for 12 slides of the heaviest kind of photo at 4K. Keep a
  few on either side of the current one. `presenter/slideshow_window.py:239`
- **#50 A 4:3 deck shows a white band.** *Fidelity, reproduced* in the strip's
  thumbnails, which the presenter and the overview also use: a quarter of the
  picture is blank. Draw at the deck's own ratio.
  `slides/thumbnails_render.py:142`
- **#51 Reset does not reset a rehearsal.** *Fidelity, reproduced.* Time spent
  before Reset still counts: 90 seconds recorded for a 30-second slide.
  `presenter/timer.py:151`

## 1.19 — Themes

**Improvements**
- **I22. The theme editor shows the real slide.** *Reuse, leaner.* Its preview
  is a web browser, not the engine that draws the deck (0004), so the two can
  differ. Use the live preview's renderer, and leave out the browser process.
  `theme_editor/preview.py`
- **I23. Choose a theme by looking at it.** *Clearer, reuse.* The chooser shows
  two blocks of colour. The app already draws and keeps a thumbnail of every
  theme; show that. `theme_chooser.py:51`
- **I24. A theme chosen for one deck stays with that deck.** *Clearer.* It also
  becomes the app's default, so every deck that names no theme changes with
  it. Change the default only when the deck has no theme of its own.
  `theme_panel.py:200`

**Fixes**
- **#52 Closing the theme editor throws the work away.** *Trust, read.* Cancel
  and Escape close it without a question. Ask, as a document does.
  `theme_editor/dialog.py:183`
- **#53 A malformed theme raises instead of being refused.** *Crash,
  reproduced* with a `theme.json` that holds a list. In the window the install
  ends in silence (read). Check types while loading.
  `slides/theme_loader.py:323`
- **#54 A theme is deleted before its replacement is in place.** *Trust,
  read,* when installing over one and when saving a bundle. Swap, as saving in
  the editor already does. `slides/theme_install.py:68`, `slides/bundle.py:154`

## 1.20 — Handing over

**Improvements**
- **I25. A lighter handout.** *Leaner, reuse.* It draws every slide again at
  1000 pixels wide, while the build has just drawn them at 960. Use those.
  Needs #50. `export_controller.py:385`
- **I26. HTML asks about reveal steps, as PDF does.** *Clearer.* The page
  always holds a copy of a slide for every step (reproduced: three copies of a
  three-step slide). `export_controller.py:239`
- **I27. An export mentions what is wrong with the deck.** *Clearer.* Missing
  pictures and cut-off text are in the banner, not in the message about the
  file you are about to send. "Exported, with 2 warnings" opens the list from
  I10.

**Fixes**
- **#55 A stylesheet can take over the exported page.** *Security,
  reproduced.* `</style>` in a theme or `custom_css` ends the stylesheet, and
  what follows becomes part of the page, such as a redirect.
  `slides/html.py:214`
- **#56 `my%20photo.png` is not found.** *Fidelity, reproduced.* That is how
  other Markdown editors write a name with a space. **Decided**, see
  below. `slides/sources.py:119`
- **#57 A crash leaves private files behind.** *Trust, reproduced.* Nothing clears
  the unpacked bundles in `/tmp` or the built pages in the cache. This machine
  holds 78 and 160, probably from test runs. Clear what no running Presence
  owns, at the start. `pres_folder.py:29`, `converter.py:442`

## 1.21 — Writing

**Improvements**
- **I28. Bold again takes bold away.** *Easier.* Bold, italic, strikethrough
  and code always add marks, so a second press gives `****word****`.
  `editor/actions.py:118`
- **I29. One way to add a slide.** *Reuse, easier.* The toolbar button drops a
  `---` at the cursor and can cut a slide in two; the strip's adds one after
  the current slide. Both use the strip's. `editor/formatting.py:12`,
  `slide_controller.py:55`
- **I30. Typing in long decks.** *Leaner.* Each key press reads and splits the
  whole text. Measure a 200-slide deck first, set a target, and touch only
  what changed. If it is fast enough already, say so and pick something else.
  `editor/markup_tags.py:110` It was: 2 ms a key at 200 slides. The pause
  after it was not. It read every slide's script and wrote every row of the
  strip again, about 16 ms in all, so that was done instead, with 10 ms as the target.

**Fixes**
- **#58 A filter changes more than it should.** *Fidelity.* Clear parts of some
  PNGs turn black (reproduced), and the photo's colour profile is dropped
  (read). `slides/image_effects.py:102`
- **#59 Image export replaces files without asking.** *Trust, read.*
  `talk_01.png` and on are overwritten, and files that fail are only left out
  of the count. `export_controller.py:348`
- **#60 The picture panel edits the wrong picture.** *Fidelity, read.* With two
  pictures on one line it always takes the first, whichever was clicked.
  `editor/picture_cursor.py:44`

## 1.22 — Finish

**Improvements**
- **I31. A faster start.** *Leaner.* Every window prepares the inspector, the
  theme chooser and a theme preview, also behind the welcome page. Measure,
  then do that work when it is first shown. `theme_panel.py:98`
- **I32. One table of keys.** *Reuse.* Shortcuts are written in the code, the
  shortcuts dialog and each tooltip. Fill the tooltips from
  `accelerators.py`.
- **I33. Themes are drawn when opened.** *Leaner.* The manager starts a thread
  and a render for every installed theme, though each picture is inside a
  closed row. `theme_manager_ui.py:252`

**Fixes**
- **#61 The CLI can overwrite the deck itself.** *Trust, reproduced.*
  `presence-cli talk.md talk.md` replaces the Markdown with a PDF.
  `slides/cli.py:42` Moved up to 1.20, because loss of work jumps the queue.
  Another deck was at the same risk: `presence-cli *.md` names the second one as
  the output. Only a PDF is written over now. #64 took its place here.
- **#62 Keys with Ctrl or Shift act on the talk.** *Trust, reproduced.* Ctrl+W
  turns the audience screen white, and Shift alone ends a blackout.
  `presenter/presenter_window.py:493`
- **#63 A talk's memory is not given back.** *Memory, read.* A build returns
  its memory to the system, the presenter does not. Measure over ten talks.
  `presenter/presenter_window.py:546` It was a leak: both windows of every talk
  stayed in memory, held by their own signal handlers.
- **#64 A test of bundles fails now and then.** *Trust, seen once.*
  `test_a_bundle_that_has_not_changed_is_not_written` failed in one full run on
  27 December and passes alone. Find out whether the test is at fault or a
  bundle is sometimes packed for nothing. `bundle_packer.py:113` The test was
  right: the packer could meet the file a save was still writing, and then
  pack it, or fail.

---

## Decisions

Agreed by Rory on 23 December 2026. Each changes something a decision note or
`SYNTAX.md` says now; the release that builds it updates that text.

| Release | Question | Decision | Changes |
|---|---|---|---|
| 1.15 | #41: who allows web pictures? | The deck asks, the person at the computer answers, once per deck. The CLI gets a `--remote-images` option. Local network addresses are never fetched, in the window or the CLI. | 0026 |
| 1.16 | #43: may a build write beside the deck? | Yes, but never over a PDF that Presence did not make. Then it builds to the cache and says so. | 0024 |
| 1.17 | #47: does `~~text~~` strike through? | Yes. The editor already offers it. | `SYNTAX.md` |
| 1.20 | #56: does `%20` in a picture's address mean a space? | Yes, if no file has the literal name. | `SYNTAX.md` |

## Rules for every release

The rules in [0013](decisions/0013-release-train.md) and
[0015](decisions/0015-working-agreement.md) stay, with these changes:

- **Three improvements and three fixes**, not two features and three fixes.
- **An improvement adds no new thing to learn.** No new menu entry, file format
  or setting. If it needs one, it is a feature and waits. The option in #41 is
  the one exception.
- **"Leaner" comes with numbers**, before and after, in the PR. No gain means
  no change.
- **"Reuse" removes code**, and the golden tests stay the same.
- **Every fix gets a test that fails without it.**
- **Security and loss of work jump the queue.** A new one goes out as a point
  release.
- **The plan has an order, not dates.** The last train missed its dates and
  then beat them.
