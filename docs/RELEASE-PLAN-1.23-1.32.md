# Release plan, 1.23 to 1.32

**Drawn up:** 27 December 2026, against `ab9fb37`. **Status:** agreed;
1.23 to 1.32 are done. The four decisions at the end were agreed the same day.

Ten releases. **No new features.** Each release holds:

- **three improvements** to something Presence already does: *easier* to use,
  *clearer* to look at (following the GNOME HIG), *leaner* on the machine, or
  *reuse*: one piece of code where there are several;
- **three bug fixes**, each about *security*, *memory*, *crashes*, *trust* or
  *fidelity*.

The bugs came from reading the source, then trying the suspects.
**Reproduced** means a script or a test window showed it on 27 December.
**Read** means the code says so and nobody has watched it happen; the first
step of such a fix is to reproduce it, and if that fails the fix is dropped.

Numbers carry on from the [last plan](RELEASE-PLAN-1.12-1.22.md): fixes at
#65, improvements at I34. They are permanent.

| Release | Name | Improvements | Fixes |
|---|---|---|---|
| 1.23 | Letting go | One way to connect, one timer, room in full modules | #65–#67 |
| 1.24 | Strangers' decks | Stop a build, say what it waits for, one set of limits | #68–#70 |
| 1.25 | Nothing half done | Save as suggests a name, recent files told apart, one file dialog | #71–#73, #95 |
| 1.26 | More than one window | Go to the open window, plain settings, one home for them | #74–#76 |
| 1.27 | Any size | The main menu, the strip by keyboard and touch, one spinner | #77–#79 |
| 1.28 | On stage | A visible blackout, a calmer header, steps drawn ahead | #80–#82 |
| 1.29 | Themes | Install a folder, plain words in the editor, shared dialogs | #83–#85 |
| 1.30 | Pictures | Spaces in names, descriptions in the panel, one address reader | #86–#88 |
| 1.31 | Faster builds | Only changed slides, lighter PDFs, a deck read once | #89–#91 |
| 1.32 | Finish | Problems in your language, accessibility, unused code | #92–#94 |

---

## 1.23 — Letting go

Memory goes first: it is the largest leak found, and 1.22 already has the cure
for it.

**Improvements**
- **I34. One way to connect a window.** *Reuse.* `Connections`, made in 1.22,
  drops a talk window's signal handlers when it closes. Built differently: a
  handler no longer holds its owner at all, so none has to be dropped, and
  `Connections` is gone (0032). #65 to #67 build on it. `handlers.py`
- **I35. One timer.** *Reuse.* Five classes each start, replace and cancel
  their own delayed call: the settle clock, layout, panels, disk watch and the
  theme preview. One small helper does all of them.
  `settle_clock.py:339`, `layout_controller.py:198`
- **I36. Room in the fullest modules.** *Reuse.* The presenter window, the
  theme editor and the document controller hold 600, 600 and 594 lines; the
  limit is 600. Split each along a seam it already has, before the releases
  below add to them.

**Fixes**
- **#65 A closed window stays in memory.** *Memory, reproduced.* Six windows
  opened and closed: all six still there, about 25 MB each after
  the first. `window.py:195`
- **#66 So do closed dialogs.** *Memory, reproduced* with Settings and the
  theme editor, five out of five each. The theme editor costs about 9 MB a
  time. `settings_dialog.py:118`, `theme_editor/dialog.py:201`
- **#67 And the rows of deleted slides.** *Memory, reproduced:* 15 out of 15,
  each with its picture. `sidebar.py:330`, `slide_row.py:110`

## 1.24 — Strangers' decks

A deck is untrusted (0026). It cannot read your files or reach your network,
but it can still make Presence work for ever.

**Improvements**
- **I37. A build can be stopped.** *Easier.* While a build runs, the chip in
  the header is greyed out and there is nothing to press. Make it stop the
  build. See decision 1. `build_coordinator.py:262`
- **I38. Say what a build is waiting for.** *Clearer.* "Building…" looks the
  same for a second and for a minute. After a few seconds, name what it is
  busy with, such as the site a picture comes from.
- **I39. One set of limits.** *Reuse.* What a file may weigh is decided in
  five places: pictures, logos, web pictures, bundles and theme zips. One
  module, used by every reader, including those of #69 and #90.

**Fixes**
- **#68 A small deck can keep a build busy without end.** *Security,
  reproduced* twice: an SVG of 1.4 KB takes 13 seconds and one of 1.9 KB did
  not finish in 25, by drawing copies of copies; one word of 32 KB did not
  finish in 12. Give a build a limit, and name the slide.
  `slides/build.py:81`
- **#69 A slow site holds a build for ever.** *Security, reproduced* with a
  site that sends a byte a second. There is a limit on waiting for each piece
  and none on the whole. `slides/sources.py:319`
- **#70 Nothing limits what a deck downloads in all.** *Security, memory,
  read.* Each web picture may be 50 MB, and there may be any number of them.
  `slides/web.py:30`

## 1.25 — Nothing half done

**Improvements**
- **I40. Save as suggests a name and a folder.** *Easier.* For anything but a
  bundle the dialog opens empty. Offer the file's own name and folder, and for
  a new deck its title. `save_as.py:49`
- **I41. Recent files told apart.** *Clearer.* The menu shows only names, so
  five decks called `talk.md` look the same. Add the folder where names
  repeat, as the welcome page always does. An underscore in
  a name was also lost: the menu took it for a shortcut key.
  `open_controller.py:91`
- **I42. One file dialog.** *Reuse.* Eight places build one, each with its own
  filters, cancel handling and missing endings.
  `export_controller.py:84`, `theme_editor/dialog.py:531`

**Fixes**
- **#71 A name with a dot loses its ending.** *Trust, reproduced.* Save as
  "Report v1.2" writes a plain file without an ending instead of a bundle, and
  Export PDF as "Talk 27.12" writes no `.pdf`. `save_as.py:73`,
  `export_controller.py:125`
  A name completed in a folder outside the four the Flatpak sees is worse: the
  file seems saved and is only a hidden, temporary one (reproduced with the
  document portal). The writer is now asked to type the whole name.
- **#72 Quitting drops an export that is still being written.** *Trust, read.*
  A bundle is waited for, an export is not, and nothing says so. Reproduced on
  28 December. `export_controller.py:198`
- **#73 Save as leaves out a file called `slides.md` in a subfolder.** *Trust,
  reproduced* with a bundle that holds `assets/slides.md`.
  `pres_folder.py:68`
- **#95 A theme can keep its own picture busy for ever.** *Security,
  reproduced; added 28 December.* 1.24 moved the slides to a process that can
  be ended, and left the pictures of themes on a thread. One endless theme kept
  every other one waiting. `theme_manager_ui.py`, `theme_editor/preview.py`

## 1.26 — More than one window

**Improvements**
- **I43. A deck that is open already is shown.** *Easier.* Presence warns that
  opening it twice "may cause conflicts" and offers only that or Cancel. Offer
  its window first. `document_questions.py:67`
  From the file manager there is nothing to ask: its window comes forward.
- **I44. Settings in plain words.** *Clearer.* "0 = count up", "Convert on
  save" on the Editor page, and subtitles that repeat their title. Say what
  each does, under the page where you would look for it.
  `ui/settings-dialog.blp`
- **I45. One home for the editor's settings.** *Reuse.* Three classes write
  them, each a different part and from its own copy. The presentation settings
  already have one shared object; give these the same. #74 follows from it.
  `settings_dialog.py:174`, `theme_panel.py:353`

**Fixes**
- **#74 One window undoes another's settings.** *Trust, reproduced.* Choose
  the dark theme in window A, change the font size in window B, and the saved
  theme is light again. Neither change reaches the other window.
  `settings_dialog.py:174`
- **#75 Choosing a theme, ratio or logo loses your place.** *Trust,
  reproduced* in a deck that names its own: the cursor goes from slide 4 to
  the end of the text, and the strip follows. Change only that one line.
  `panel_controller.py:215`
- **#76 The same file can be opened twice without a question.** *Trust,
  read.* Reproduced on 28 December, for a deck and for a bundle. After Save as, the path is kept as it was given, and compared with
  one whose links are followed. On this Fedora, `/home` is such a link.
  `document_controller.py:489`

## 1.27 — Any size

**Improvements**
- **I46. The main menu, as GNOME does it.** *Clearer.* It sits at the start of
  the header bar, where the HIG puts it at the end, and it has some twenty
  entries. Move it, group it, and take out what the Export button already
  offers. Decision 2. `ui/main-window.blp`
- **I47. The strip works without a mouse.** *Easier.* Move, duplicate and
  delete are behind a right click only. Open the same menu with the Menu key,
  Shift+F10 and a long press, and let Alt+Up and Alt+Down work there as they
  do in the text. `slide_row.py:127`
- **I48. One spinner.** *Clearer, reuse.* Five places use the old GTK spinner,
  started and stopped by hand. `Adw.Spinner` is GNOME's current one and needs
  neither.

**Fixes**
- **#77 The inspector pushes the window's edge out of sight.** *Trust,
  reproduced* in a window 620 wide: the inspector runs 41 pixels past the
  edge, and the Close button is gone. Let it lie over the editor when there is
  no room, as the strip does. `ui/main-window.blp`
- **#78 The presenter does not fit beside the slides.** *Fidelity,
  reproduced.* With one screen each gets half. The presenter needs at least
  852 pixels, and half of a 1366 laptop is 683. `presenter/presenter_window.py:249`
  On such a screen both windows were also maximised by the desktop, because
  they were made smaller only after they were shown.
- **#79 A dragged slide lands below the line that is shown.** *Trust,
  reproduced* when dragging down: the line is above the slide you point at,
  and the slide ends up under it. `sidebar.py:430`, `slide_row.py:39`

## 1.28 — On stage

**Improvements**
- **I49. See that the screen is black.** *Clearer.* Nothing in the presenter
  shows a blackout; the speaker faces the room and not the screen. Keep the
  button pressed in, and mark the current slide. `presenter/presenter_window.py:424`
- **I50. A calmer presenter header.** *Clearer.* It holds a dozen buttons and
  five readings, close together, and two buttons that both leave the talk.
  Keep the clock, the pace and the way forward and back in sight; group the
  rest. Helps #78. `ui/presenter-window.blp`
- **I51. Steps are drawn ahead.** *Leaner.* The presenter's pictures of reveal
  steps are drawn when you press the key, on the thread that answers the key,
  and all of them are kept. Do as the audience screen does. Measure the delay
  first. `presenter/presenter_window.py:375`
  A step forward took 300 ms on slides with a large photo, and takes 1 ms.

**Fixes**
- **#80 A blackout is forgotten halfway.** *Trust, reproduced.* Press B, then
  click Next: the room sees slides again, but the presenter still counts it as
  black, and the next arrow key does nothing.
  `presenter/presenter_window.py:332`
- **#81 The clock warns when nothing is wrong.** *Fidelity.* With a target of
  five minutes it is orange from the first second (reproduced). Without any
  target it turns orange after 25 minutes and red after 35 (read).
  `presenter/timer.py:172`
- **#82 Closing the deck during a talk leaves loose ends.** *Trust, read.* The
  computer is kept awake until Presence quits, and what a rehearsal measured
  is lost. `presenter/presenter_window.py:234`
  Reproduced on 29 December for quitting only. A talk whose deck is closed
  goes on, and keeps its times when it ends; Quit ended Presence without
  closing it.

## 1.29 — Themes

**Improvements**
- **I52. Install a theme from a folder.** *Easier.* The dialog says "folder or
  .zip" and accepts only a zip. Take both, and a drop onto the page.
  `theme_manager_ui.py:293`
- **I53. Plain words in the theme editor.** *Clearer.* "Fork as new theme",
  "Identifier" and "17.1:1 (AAA)" assume you know the terms. Say "Make a
  copy", work out the identifier and put it under Advanced, and say whether a
  colour is readable. `ui/theme-editor.blp`, `theme_editor/preview.py:70`
  Nothing opened a built-in theme any more, so nobody could reach "Fork": the
  copy is now made from the theme's row, and the read-only editor is gone. A
  second copy of a theme also replaced the first without a word.
- **I54. The themes pages use the app's own dialogs.** *Reuse.* They build
  their own questions, toasts and errors, print to the terminal, and reach
  into the window's private parts. `theme_manager_ui.py:340`

**Fixes**
- **#83 A theme that cannot be removed is half removed.** *Trust, reproduced*
  with a folder that cannot be written: the message says the theme was not
  found, though it is still in the list. Move it aside first, as installing
  does. `slides/theme_install.py:184`
  With a locked folder inside the theme, everything else in it was deleted.
- **#84 One accented letter stops a theme from being edited.** *Crash,
  reproduced* with a stylesheet that is not UTF-8. Read it as a deck is read.
  `theme_editor/form.py:83`
  A deck in that theme was drawn without its stylesheet, too.
- **#85 A theme can take the place of a built-in one.** *Trust, reproduced*
  with a package called `light`: every deck on Light changes, and the window
  offers no way to remove it. Refuse, or install it under another name.
  It is `light-2`, also when it was installed before this release.
  `slides/theme_install.py:219`

## 1.30 — Pictures

**Improvements**
- **I55. A new deck takes a picture with a space in its name.** *Easier.* It
  is refused until you save (reproduced), and most screenshots have spaces.
  Since 1.20 an address may hold `%20`, so write that.
  `editor/image_files.py:174`
- **I56. Describe a picture in the panel.** *Easier.* The panel shows the
  description in small grey text; to change it you go back to the brackets in
  the text. Make it a field. It stays a description, never an instruction
  (0003). `ui/image-panel.blp`
- **I57. One reader of picture addresses.** *Reuse.* Four functions each work
  out which file an address means, and they differ. #86 is the result.
  `slides/sources.py:119`, `slides/utils.py:282`, `slides/image_effects.py:93`,
  `slides/live.py:54`

**Fixes**
- **#86 A `file://` picture loses its filter and its shape.** *Fidelity,
  reproduced.* A filter is skipped if the name has a space, and the automatic
  layout cannot measure the picture. `slides/image_effects.py:121`
- **#87 A logo with a familiar name replaces the old one.** *Trust, read.* The
  app keeps one copy per file name, so choosing another `logo.png` also
  changes it in the windows that still use the first. `session.py:212`
- **#88 Exported images sort wrongly past 99.** *Fidelity, reproduced:*
  `_100` comes before `_11`. Use as many digits as the deck needs.
  `export_controller.py:392`

## 1.31 — Faster builds

**Improvements**
- **I58. Only changed slides are drawn again.** *Leaner.* Drawing the strip's
  pictures takes two thirds of a rebuild: 1.4 of 2.0 seconds for 40 slides
  with ten large photos, 4.1 of 5.7 for 120. Keep the pictures of slides that
  are the same. `slides/thumbnails_render.py:88`
- **I59. Lighter PDFs.** *Leaner.* A photo goes in at the camera's size, so
  five photos made a 30 MB PDF. Shrink what is far larger than any screen can
  show. Decision 3. `slides/build.py:81`
- **I60. A deck is read once per build.** *Reuse.* The converter reads
  the same text twice, and the coordinator and the web question again (0017).
  Measured: a second reading takes 0.3 ms, so the gain is only in the code.
  `converter.py:365`

**Fixes**
- **#89 Closing during a build leaves the build behind.** *Trust, reproduced.*
  The cache folder is removed and the build then makes a new one, with the
  deck in it, until the next start. `converter.py:480`
- **#90 Presence reads whatever it is given.** *Crash, memory.* A pipe that is
  named `.md` freezes the window (reproduced), and a file of several gigabytes
  is read whole (read). Take ordinary files, up to 50 MB. The command line
  still reads from a pipe.
  `slides/files.py:76`
- **#91 An open bundle can fill the memory.** *Memory, read.* It is unpacked
  in `/tmp`, which is memory on many systems, this one included, and may take
  2 GB. Unpack on disk, in the cache. The folder rules of 0024 stay.
  `scratch.py:39`

## 1.32 — Finish

**Improvements**
- **I61. Problems in your own language.** *Clearer.* The banner and its list
  are English in a Dutch window, right where help is needed. Let the library
  say what is wrong and with what, and the window put it into words. The CLI
  stays English. Decision 4. `slides/diagnostics.py`
- **I62. Usable with a keyboard and a screen reader.** *Easier.* Go through
  every window with Orca, large text and high contrast, and fix what is found.
  Start with what a colour alone says: the clock, the notes pencil, "FULL".
- **I63. Take out what nobody uses.** *Reuse.* A search found names that only
  a test uses, such as `cleanup_pres_temp`, `paste_picture` and
  `spellcheck_available`. Remove them, and add the search to the tests.

**Fixes**
- **#92 One damaged settings file loses every setting.** *Trust, reproduced.*
  It is read as empty, and the next change is saved over it. Set the damaged
  one aside. `session.py:465`
- **#93 An autosave that cannot be read says nothing.** *Crash.* Reading one
  that is not UTF-8 raises an error (reproduced) that the window does not
  catch (read), so Restore does nothing. `draft_recovery.py:118`
- **#94 Some files are kept for ever.** *Trust, read.* Old logos, and the
  rehearsal times of decks that are gone. Autosaves already have a rule.
  `session.py:212`, `session.py:242`

---

## Decisions

Agreed on 27 December 2026. Each changes a decision note, which is updated in
the release named.

| | Release | Question | Answer | Changes |
|---|---|---|---|---|
| 1 | 1.24 | May a build run in a process of its own? | Yes. A thread cannot be stopped, so without this there is no Stop and no real limit (#68, I37). It would also give all its memory back. Measure start-up and memory first. | 0024 |
| 2 | 1.27 | May the main menu move to the end of the header bar? | Yes. Every GNOME app has it there, but it changes a habit. | 0030 |
| 3 | 1.31 | May a photo in the PDF be smaller than the original? | Yes, at twice the size it needs on a 4K screen, so zooming still works. | 0024 |
| 4 | 1.32 | May the window translate what a build says? | Yes. The same problem in both, with English in the CLI. | 0019 |

## Rules for every release

They are those of the last plan:

- **An improvement adds no new thing to learn.** No new menu entry, file
  format or setting. If it needs one, it is a feature and waits. Stop (I37)
  is the one exception: it uses a button that is there already.
- **"Leaner" comes with numbers**, before and after, in the PR. No gain means
  no change.
- **"Reuse" removes code**, and the golden tests stay the same.
- **A golden test that has to change**, as I59 may need, gets its reason in
  the PR.
- **"Clearer" is looked at**, in light and dark, wide and narrow, in English
  and Dutch, and held against the HIG.
- **Every fix gets a test that fails without it.**
- **Security and loss of work jump the queue.** A new one goes out as a point
  release.
- **The plan has an order, not dates.**

## Looked at and left out

- **Opening a large bundle in the background.** 150 MB opened in 0.07 seconds
  here, so there is nothing to gain.
- **Reading themes less often.** Checking 32 of them takes half a
  millisecond.
- **Save and Undo buttons, and a table editor.** Decided against (0012).
