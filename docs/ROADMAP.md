# Presence 1.x roadmap

**What is next:** releases 1.33 to 1.41, in
[`RELEASE-PLAN.md`](RELEASE-PLAN.md). The two plans before it,
[1.12 to 1.22](RELEASE-PLAN-1.12-1.22.md) and
[1.23 to 1.32](RELEASE-PLAN-1.23-1.32.md), are finished. This page is the record of what has shipped.

Ten releases, v1.1 to v1.10, one every two weeks. Each ships two features and
three fixes. The fixes came from reading all of `src/presence` with four
questions in mind: security, dead code, efficiency and legibility.

**Status, 23 December 2026:** the train is complete. v1.1 to v1.10 have
shipped (plus seven point releases). It ran about six weeks behind its
original dates and then caught up: v1.7 shipped ten days before its own
date, v1.8 more than three weeks before, v1.9 more than five weeks before,
and v1.10 more than seven weeks before. The decision was **not to replan**,
so the dates below are still the original ones.

Fix numbers are permanent. Dropped fixes keep their number so that references
like "fix 29" stay correct. Five fixes were dropped on 17 December because the
refactor plan (`docs/REFACTOR-PLAN.md`, PR #1) replaces the code
they touch. Doing them first would mean doing the work twice.

Rules for every release: see [`decisions/0013-release-train.md`](decisions/0013-release-train.md).

---

## Shipped

| Version | Name | Shipped | What |
|---|---|---|---|
| 1.1.0 | Safe to open | 23 Sep 2026 | A deck may only read its own folder and installed themes (`slides/sources.py`); the Flatpak runs nothing on the host; build HTML moved to the cache; tagged PDFs with alt text; Export PDF asks about reveal steps. Fixes #1–#3. |
| 1.1.1 | — | 9 Oct 2026 | Signed Flatpak repository on GitHub Pages, so GNOME Software updates Presence. |
| 1.1.2 | — | 9 Oct 2026 | The real version in About and `--version` (fix #30, pulled forward). |
| 1.2.0 | Keep every word | 23 Oct 2026 | Notices edits made by other programs; File › New starters; fixes #4–#6. |
| 1.3.0 | Bundles that travel | 17 Dec 2026 | A `.pres` carries its theme; paste pictures; fixes #7–#9. |
| 1.4.0 | Presenter, part one | 18 Dec 2026 | Slide grid (G); pause the timer (P), time of day and time on this slide; new app ID `io.github.rorynuijens.Presence`, with existing installs migrated; fixes #10–#12a. |
| 1.5.0 | Rehearse | 18 Dec 2026 | Rehearse (Shift+F5) times every slide, shown beside the estimate; one-screen mode opens the audience view beside the presenter; fixes #13–#14, plus `.pres` temp folders no longer left behind. |
| 1.6.0 | Instant typing | 21 Dec 2026 | Spell checking (libspelling, built into the Flatpak) in the deck's `lang`, skipping code, picture tags and frontmatter; Alt+↑/↓ and a strip menu to move, duplicate and delete a slide as a single range edit (`slides/slide_ops.py`); fixes #16 and #16a. |
| 1.7.0 | For theme authors | 21 Dec 2026 | Slide variants (`<!-- class: -->`, a checked `<!-- background: -->`), a deck `footer:` and `<!-- number: off -->`; edited themes keep their folder; theme caches keyed on file contents; one colour parser (`slides/colours.py`); CLI options outrank the frontmatter; fixes #19–#21b. |
| 1.36.1 | A chart squashed by an ornament | 31 Dec 2026 | A theme's strip or ornament on the slide was measured as if it were the slide, so Mumbai and Tokyo left a chart almost no height; `chart_measure.py` skips pseudo-elements, and the test asks that a chart stands beside three bullets in every theme that ships (PR #76) |
| 1.36.0 | Charts, part two | 31 Dec 2026 | What is bold in a chart's table stands out, `stacked` draws bars made of parts with their total, and a lone chart goes beside two lines of words or more (I75, I76, 0035); a chart's height follows from the theme's own headings, measured once per stylesheet (`slides/chart_measure.py`), where seven themes could clip it, and the live preview has its colours; a callout keeps the quote inside it, two columns work beside a picture, and a theme name without Latin letters gets its own identifier (fixes #105–#107) (PR #75) |
| 1.35.1 | Zoom in any shape | 31 Dec 2026 | The part to zoom in on is exactly what was dragged over, in any shape and as large as fits, instead of a part in the slide's own shape (0028) (PR #74) |
| 1.35.0 | In the room | 31 Dec 2026 | Holding L, or a button, shows a dot on the audience's screen where the speaker points in the presenter; dragging over a part of the slide shows the room that part, drawn again from the PDF, and Escape shows the whole slide (`presenter/pointing.py`); the presenter frames what the room sees (I72–I74, 0028, 0030); pages are drawn for the screen the window is really on, Home, End, the number pad and `.` work (`presenter/keys.py`), and a full disk no longer leaves a rehearsal half closed (fixes #102–#104) (PR #73) |
| 1.34.1 | A window freed safely | 30 Dec 2026 | A closed window could crash Presence if Python freed it at a bad moment, because PyGObject cannot pass a signal's object along then; the editor uses `do_unroot()` instead of `notify::root` (0032) (PR #71) |
| 1.34.0 | Sections and skipping | 30 Dec 2026 | The slides of a section are indented in the strip and fold away; `<!-- skip -->` and `<!-- skip: section -->`, or the strip's menu, leave slides out of the talk, the exports, the agenda, the numbers and the time (`slides/skip.py`); they stay in the strip and the presenter's grid, from a PDF of their own in the cache, never the one beside the deck (I68–I71, 0036); a slide's name keeps its underscores, a first slide with any list, code or table is no cover, and the cover's notes no longer change the numbering (fixes #99–#101) (PR #70) |
| 1.33.0 | Charts | 30 Dec 2026 | `<!-- chart: bars -->` above a table draws it as `bars`, `lines` or `shares`, in six colours made from the theme's (`slides/chart.py`, `chart_html.py`, `css_chart.py`); the drawing is the table itself, so a screen reader gets one; what cannot be drawn stays a table and says why (I64–I67, 0035); a pasted picture stays while a draft shows it, a link to a file no longer puts the writer's folders in the PDF (`slides/links.py`), and a block of code keeps its first indent (fixes #96–#98) (PR #69) |
| 1.32.0 | Finish | 30 Dec 2026 | The window explains a build's problems in its own language, while the command line stays English (`slides/message.py`); the text, the strip, the script and the sliders have names for a screen reader, no colour says something alone, and large text and high contrast work in both windows; names only the tests used are gone, and a test keeps them out (I61–I63); a damaged settings file is set aside, an autosave that is not text says so, and old logos and the rehearsal times of decks that are gone are cleared (fixes #92–#94) (PR #67) |
| 1.31.0 | Faster builds | 30 Dec 2026 | Only slides whose page changed are drawn again (`slides/page_prints.py`), so a rebuild of 40 slides with ten photos takes 1.3 seconds instead of 3.4; a photo larger than twice what a 4K screen shows is made smaller in the PDF (`slides/lighter.py`); a deck is read once per build (I58–I60); closing during a build leaves nothing in the cache; pipes and texts over 50 MB are refused, though the command line still reads a pipe; a bundle unpacks on disk, in the cache, instead of in `/tmp` (fixes #89–#91) (PR #66) |
| 1.30.0 | Pictures | 29 Dec 2026 | A draft takes a picture whose name has spaces or brackets, written as `%20`; the picture panel has a field for the description, which follows what is typed in the text; which file an address means is worked out in one place (`slides/addresses.py`) (I55–I57); a `file://` picture is shown, measured and filtered as any other, and one on another computer no longer ends the build; a second logo with the same file name is a change every window hears of; exported images are numbered with as many digits as the deck needs (fixes #86–#88) (PR #65) |
| 1.29.1 | City themes | 29 Dec 2026 | Twenty themes named after places come with Presence (`src/presence/city_themes/`), under CC0 with their fonts under the OFL; a theme of the same name that somebody installed wins (0034) (PR #64) |
| 1.29.0 | Themes | 29 Dec 2026 | A theme installs from a folder, a zip or a drop on the page; a built-in theme can be copied from its row, the editor works out the identifier and says whether a colour is readable; the themes page asks and answers with the app's own dialogs (I52–I54); a theme is removed whole or not at all; a stylesheet that is not UTF-8 is read as a deck is; a theme called `light` is `light-2` and leaves Light alone; a second copy no longer replaces the first (fixes #83–#85) (PR #63) |
| 1.28.0 | On stage | 29 Dec 2026 | The presenter says when the room's screen is black or white; its header keeps the clock, the pace and the way through, and the rest is in a menu; pictures of reveal steps are drawn ahead (`presenter/drawn_pages.py`, shared with the audience screen), so a step takes 1 ms instead of 300 (I49–I51); a blackout is not forgotten halfway; the clock warns only near the end of a target; quitting ends the talk, so a rehearsal keeps its times (fixes #80–#82) (PR #62) |
| 1.27.0 | Any size | 28 Dec 2026 | The main menu is the last button of the header bar and leaves exporting to the Export button; the strip's slides move with Alt+↑/↓ and its menu opens by key and long press; every spinner is an `Adw.Spinner` (I46–I48); in a narrow window the strip gives way first and then the inspector lies over the text; the presenter fits in half a laptop's screen; a dragged slide lands where the line is (fixes #77–#79) (PR #61) |
| 1.26.0 | More than one window | 28 Dec 2026 | Opening a deck that is open already leads to its window; Settings say what each one does, and when the PDF is rebuilt is on the Presentation page; the editor's settings and the app's theme, ratio and logo are one `EditorPrefs` for every window (I43–I45); one window no longer undoes another's settings; a choice in the inspector changes one line and keeps the cursor's slide; a file saved through a link is known by its real path (fixes #74–#76) (PR #60) |
| 1.25.0 | Nothing half done | 28 Dec 2026 | Save as suggests a name and folder; recent files with one name show their folder; every file chooser is in `file_dialogs.py` (I40–I42); a name with a dot gets its ending, and one the document portal would hide is refused; closing waits for an export (`unfinished.py`); Save as takes along a `slides.md` in a subfolder; theme pictures are drawn in a process that can be ended (fixes #71–#73, #95) (PR #59) |
| 1.24.0 | Strangers' decks | 28 Dec 2026 | Slides are drawn in a process that can be ended (`slides/worker.py`, 0033); the header chip stops a build, and says what a long one is busy with; every size and time limit is in `slides/limits.py` (I37–I39); a build that gets no further is ended and the slide named; web pictures have a limit on their time, and on what they load together (fixes #68–#70) (PR #58) |
| 1.23.0 | Letting go | 27 Dec 2026 | A handler no longer holds its owner (`handlers.py`, 0032); one `Delayed` for five hand-written timers; the presenter window, theme editor and document controller are split (I34–I36); closed windows, closed dialogs and the rows of deleted slides are freed (fixes #65–#67) (PR #57) |
| 1.22.0 | Finish | 27 Dec 2026 | The inspector reads the themes when it is first seen; app keys are written only in `accelerators.py`, which the shortcuts dialog and the tooltips read; the manage page draws a theme when its row is opened (I31–I33); a shortcut or a stray key does nothing to a talk; a talk's windows are freed when it ends; a file still being written is not packed into a bundle (fixes #62–#64) (PR #54) |
| 1.21.0 | Writing | 27 Dec 2026 | Bold, italic, strikethrough and code take their marks away again; the toolbar adds a slide as the strip does; a pause in typing reads and rewrites only the slide that changed (I28–I30); a filter keeps clear parts, an RGB colour profile and 16-bit greys; exporting images asks before replacing any; the picture panel edits the picture under the cursor (fixes #58–#60) (PR #53) |
| 1.20.0 | Handing over | 27 Dec 2026 | The handout uses the pictures the build drew; Export HTML asks about reveal steps; an export's message counts the deck's problems and opens the list (I25–I27); a stylesheet cannot end its own element; `%20` in a picture's address is a space; unpacked bundles and builds sit in locked folders, and the next start clears what a crash left (`scratch.py`) (fixes #55–#57); `presence-cli` writes over nothing but a PDF (#61, moved up from 1.22) (PR #52) |
| 1.19.0 | Themes | 26 Dec 2026 | The theme editor and the chooser show a real slide in the theme (`slides/theme_sample.py`), and the editor's web process is gone; a theme or ratio chosen for a deck that names its own stays with that deck; closing the editor asks about changes; a malformed theme is refused; a theme is never deleted before its replacement is in place (PR #51) |
| 1.18.0 | On stage | 26 Dec 2026 | The presenter rests between two seconds; an audience view closed by accident comes back from the screen button; the clock, the pace and the outside-change banner are translated, and the test finds a sentence put together before it is shown (I19–I21); the talk keeps two pages, not all of them; pictures of slides have the deck's own shape; Reset resets a rehearsal (fixes #49–#51) (PR #50) |
| 1.17.0 | What you see | 26 Dec 2026 | "Up to date" counts the pictures, theme, logo and stylesheet a build was made from (#46); a damaged picture is named with its slide (#48); everything that waits for a build runs when it lands; the window and the command line share one build (`slides/build.py`); the strip unpacks only the pictures near the view; the logo slider builds once, when it rests (I16–I18) (PR #49) |
| 1.16.0 | The right PDF | 26 Dec 2026 | A build only writes over a build, told by a mark at the end of the file, so a PDF from elsewhere and an exported one stay as they are (`build_file.py`); a build that lands after another deck was opened is ignored (fixes #43–#45); every export goes one way, stops its spinner whatever happens, and offers to open the result; slide images are drawn and written one at a time (I13–I15) (PR #48) |
| 1.15.1 | — | 25 Dec 2026 | The guide, a deck that explains Presence and opens on the first launch (`src/presence/guide/`, 0031), later from F1, the menu and the welcome page; `~~words~~` are crossed out; a slide pinned to dark or light can be read in any theme (`slides/css_pinned.py`) (PR #45). |
| 1.15.0 | Pictures | 25 Dec 2026 | The banner counts a build's problems and opens a list that goes to the slide (`problem_list.py`); pictures are treated at the size of the slide; one way in and one list of types for a picture or a logo (I10–I12); a picture has 75 million pixels at most; a deck asks for web pictures and the person at the computer answers, naming the sites, and the local network is never reached (`web_pictures.py`, `slides/web.py`, `--remote-images`); photos taken on their side are measured and treated upright (fixes #40–#42) (PR #44) |
| 1.14.0 | Bundles | 24 Dec 2026 | A bundle is packed on a thread (`bundle_packer.py`), with pictures stored as they are, and not at all when nothing changed; an autosave is silent and goes when its words are saved or discarded; every kept file goes through `slides/files.py`; unusual zips are refused with a reason, old file dates are accepted, and the theme editor's preview loads nothing (fixes #37–#39) (PR #43) |
| 1.13.0 | Opens anything | 24 Dec 2026 | A file keeps its encoding, byte order mark and line endings (`files.read_text`); no settings block crashes or floods the parser; a damaged settings file costs only its bad values (fixes #34–#36); a settings block that cannot be read names its line; the strip follows the cursor and otherwise stays put; one place works out theme, ratio, logo and stylesheet (`slides/render_context.py`) (I4–I6, PR #42). |
| 1.12.0 | Safe on disk | 23 Dec 2026 | Files are swapped, never emptied first (`slides/files.py`); a damaged `.pres` leaves the open one alone, and a bundle that was not written is not "saved" (fixes #31–#33); the find bar moves and counts; Save as asks once and brings the pictures (`save_as.py`); `--watch` follows every save (I1–I3, PR #41). Also refactor Phases 7 and 8, and the shortcuts in an `Adw.ShortcutsDialog`. |
| 1.11.0 | — | 23 Dec 2026 | The slide marks are read by the Markdown parser, so what is in code stays code (`slides/syntax.py`, `docs/SYNTAX.md`, refactor Phase 6, decision 0021, PR #33). |
| 1.10.3 | — | 23 Dec 2026 | No module over 600 lines and every static widget tree in Blueprint, with no visible change (refactor Phase 5, PR #30); the theme editor's font search filters; the Dutch interface says "je", and more of its picture and theme labels are translated (PR #31). |
| 1.10.2 | — | 23 Dec 2026 | The live preview keeps its parsed stylesheet, screen-sized pictures and finished frames (`slides/live.py`, refactor Phase 4): render p95 from 192 to 84 ms on the 40-slide deck; heading tracking in whole pixels (PR #27); the Settings dialog and shortcuts window in Blueprint, with no visible change (refactor Phase 5a, decision 0020). |
| 1.10.1 | — | 23 Dec 2026 | The Flatpak carries its translations: 1.10.0 left them in a `.Locale` extension nobody could install, so its window stayed in English. CI now looks for them in every bundle (`build-aux/check-bundle.sh`). |
| 1.10.0 | Hand-off | 22 Dec 2026 | A welcome page replaces reopening the last deck (`welcome.py`); the window is translatable and ships in Dutch, reviewed by a native speaker (`i18n.py`, `po/`, decision 0019); fixes #28, #28a, #28b and #29. |
| 1.9.0 | Leaner | 22 Dec 2026 | Export › Script… writes the speaker notes as Markdown or plain text (`slides/script_export.py`); an optional crossfade between stops on the audience screen, vetoed by reduced motion (`motion.py`); fixes #25, #25a and #25b. |
| 1.8.2 | — | 22 Dec 2026 | Opening a Markdown file in a window that had a `.pres` open no longer packs that file's folder into the bundle (the window hung while a `.pres~` grew without end). |
| 1.8.1 | — | 22 Dec 2026 | Security: a deck picture can no longer reach Ghostscript (Pillow opens only PNG, JPEG, GIF, WebP, BMP and TIFF, through `utils.open_picture()`); WeasyPrint 68.1 → 70.0 (GHSA-r543-q48m-4c9j, GHSA-jf6q-chmf-3h3v); the theme contract re-measured by `build-aux/css_support.py`. |
| 1.8.0 | Richer slides | 21 Dec 2026 | The agenda slide (`<!-- agenda -->`, sections are single-`#` headings; `slides/agenda.py`); self-contained HTML export (`slides/self_contained.py`); the deck's logo outranks the app's and the size slider works; build, theme chooser and theme editor memory released; fixes #22–#24b. Maths dropped (decision 0018). |

---

## v1.4 — Presenter, part one

*Originally due Fri 20 Nov 2026. **Shipped 18 Dec 2026** as 1.4.0 (PR #5).* The presenter view gets reliable controls
during a live talk, and reading pages back stops growing quadratically.

**Features**
- **Slide overview.** G in the presenter opens a grid of every slide. Click or
  Enter jumps to it; the audience keeps the current slide until one is picked.
- **Clock controls.** Pause and resume (P), the time of day, and time spent on
  the current slide next to the pace readout.

**Fixes**
- **#10** The audience screen ignores the keyboard and clickers (no key handler
  on `SlideshowWindow`), and the timer drifts because it counts callbacks
  instead of reading a monotonic clock.
- **#11** Reading pages back is quadratic (`pagination.py`), and every
  rasterize reparses the whole PDF with Poppler. Keep one Poppler document
  per presenter session.
- **#12** Code nothing calls: `build_preview()`, `slide_w`/`slide_h`, the
  strip's 120-word fallback, the "Missing files" menu, and unused parameters.
- **#12a** *(added 17 Dec)* Ctrl+Q closes every window without asking about
  unsaved changes. `app.quit` calls `Application.quit()` directly, so
  `close-request` never fires. Close the windows one at a time instead, and
  stop if the writer cancels.

**Ships the app ID change** (refactor Phase 1b, decision 0000). The 1.4.0
metainfo release note must say: "Application ID changed to
io.github.rorynuijens.Presence; existing installs migrate automatically."
The `<release>` entry cannot go in before the version is bumped, because
`tests/test_version.py` holds the newest one to `pyproject.toml`. Before
tagging, check that the Pages repository serves both refs:
`flatpak remote-ls --all presence` should list the new ID and the old one.

## v1.5 — Rehearse

*Originally due Fri 4 Dec 2026. **Shipped 18 Dec 2026** as 1.5.0 (PR #7).*

**Features**
- **Rehearsal timings.** A Rehearse mode records how long each slide really
  takes. The strip and the pace readout show measured times next to the
  words-per-minute estimate.
- **One-screen mode.** With one monitor, the audience view opens as a window
  beside the presenter instead of fullscreen on top of it.

**Fixes**
- **#13** The error banner hides the real error behind "check your Markdown".
- **#14** Dialogs reach into `MainWindow`'s private fields. Add a
  `PresentationPrefs` dataclass with one owner and extend
  `test_host_protocols.py` to cover the dialogs.
- ~~**#15** Folds are wrong when slide text also appears in the frontmatter.~~
  Moved to refactor Phase 2 (`parse_deck()` owns slide offsets), and fixed
  there, along with the same search in the two-column split.

## v1.6 — Instant typing

*Originally due Fri 18 Dec 2026. **Shipped 21 Dec 2026** as 1.6.0 (PR #9).*

**Features**
- **Spell checking** with libspelling, skipping code, image tags and
  frontmatter, in the language from the frontmatter's `lang`.
- **Move slides from the keyboard.** Alt+↑ / Alt+↓, and a strip context menu
  with Move up, Move down, Duplicate and Delete. A move must touch only the
  moved slide's text: take its span from the model if Phase 2 has landed,
  otherwise from `compute_slide_start_lines()`, never by re-joining
  `split_slides()`.

**Fixes**
- **#16** Every keystroke rescans the whole document four times. Re-tag only
  the changed lines; move full scans to `SettleClock`'s settle point.
- **#16a** *(added 18 Dec)* Monitor hotplug is only half cleaned up. The
  per-monitor `invalidate` handlers in `SlideshowWindow` are connected and
  never disconnected, so a closed slideshow stays alive through them (the
  list's own handler is disconnected). `PresenterWindow` queues
  `_update_monitor_indicator` from `items-changed` with no closing guard, so a
  callback can reach a window that is already closing. Keep the handler ids,
  disconnect them in `close_by_presenter()`, and guard the idle callback. The
  test unplugs a monitor from a fake list and closes the window with the
  signals still connected. The crash itself was fixed earlier, by not
  re-seating the slideshow on hotplug (`_on_monitors_changed`).
- ~~**#17** The editor's slide bands disagree with the deck.~~ Moved to
  refactor Phase 2 (one definition of a slide), and fixed there.
- ~~**#18** Dragging one slide rewrites every slide.~~ Moved to refactor
  Phase 2 (slide offsets from the model), and fixed there, for the strip's
  add button too.

## v1.7 — For theme authors

*Originally due Thu 31 Dec 2026. **Shipped 21 Dec 2026** as 1.7.0 (PR #12).*

**Features**
- **Slide variants.** `<!-- class: quote -->` stamps `data-class` on a slide;
  `<!-- background: #0a3d62 -->` sets a checked colour. Documented in
  `THEME-CONTRACT.md`.
- **Footer and numbering.** A `footer:` frontmatter key, and
  `<!-- number: off -->` for one slide.

**Fixes**
- **#19** Editing a theme deletes its `assets/` and sometimes its fonts, and
  saves into a second folder. Copy the existing folder and write over it.
- **#20** Theme previews and colours go stale after an edit (caches keyed on
  the wrong things).
- **#21** Three copies of the colour helpers disagree; move them into one
  `colours.py` that parses what the CSS allowlist accepts.
- **#19a** *(added 18 Dec)* The theme editor's font and zip file dialogs are
  local variables, so nothing holds them while they are open; keep the
  reference the rest of the app keeps (`theme_editor.py`).
- **#21a** *(added 18 Dec)* `presence-cli --help` says frontmatter overrides
  `--theme`, but an explicit non-default theme wins, because only the value
  `light` is treated as "not given". Make the option default to `None` and
  let the frontmatter win over the default only (`slides/convert.py`).
- **#21b** *(added 18 Dec)* `--install-theme` prints the zip's file name as
  the install location instead of the folder the theme went into
  (`slides/cli.py`). Print the path `install_theme()` returns.

## v1.8 — Richer slides

*Originally due Fri 15 Jan 2027. **Shipped 21 Dec 2026** as 1.8.0 (PR #16).*

**Features**
- **Agenda slide.** `<!-- agenda -->` fills a slide with the section titles,
  updated on every build.
- ~~**Maths.** `$…$` and `$$…$$` rendered offline to SVG with matplotlib
  mathtext.~~ Dropped on 21 Dec 2026: matplotlib and the numpy it needs would
  add about 88 MB to an 89 MB Flatpak (decision 0018).

**Fixes**
- **#22** The progress bar disappears on themes with named or `rgb()` accents
  (`teal33` is not a colour).
- **#23** The logo controls fight the document, and the size slider does
  nothing. Let the frontmatter win, as theme and ratio already do.
- **#24** The "self-contained" HTML export isn't: inline images and fonts as
  data URIs through the source policy's fetcher.
- **#24a** *(added 18 Dec)* `list_untitled_recoveries()` calls `stat()` again
  while sorting, outside the `try`, and raises if a draft disappears in
  between (`session.py`). Read each file's mtime once, in the loop.
- **#24b** *(added 18 Dec)* A strip row accepts a drop of any integer,
  including one dragged from another window's strip (`sidebar.py`). Accept
  only a drag that began in this strip.

## v1.9 — Leaner

*Originally due Fri 29 Jan 2027. **Shipped 22 Dec 2026** as 1.9.0 (PR #21).*

**Features**
- **Transitions.** An optional crossfade between stops in the audience window,
  off when the system asks for reduced motion.
- **Export the script.** Speaker notes as Markdown or plain text, with slide
  titles as headings.

**Fixes**
- **#25** The render path repeats fixed costs (directory creation, Pygments
  plugin scans, regex compiles, per-picture `stat()`). Cache each one.
- ~~**#26** Code-fence scanning is quadratic.~~ Dropped: refactor Phase 6
  (markdown-it plugins replace the regex splitters).
- ~~**#27** Image-treatment code that can never run.~~ Dropped: refactor
  Phase 6 (deletes `parse_image_layout()` and the token path).
- **#25a** *(added 18 Dec)* The current-slide tint and focus-mode wash are
  cleared and re-applied across the whole buffer on every edit, because
  `_update_badge_starts` resets `_tinted_block`. Repaint only when the block
  changes, and test it with the same spy fix #16 used (`editor.py`).
- **#25b** *(added 18 Dec)* `Converter._run` catches `BaseException`, so a
  `KeyboardInterrupt` or `SystemExit` reaches the banner as a failed build.
  Catch `Exception` (`converter.py`).

## v1.10 — Hand-off

*Originally due Fri 12 Feb 2027. **Shipped 22 Dec 2026** as 1.10.0 (PR #23).*

**Features**
- **Translatable interface.** See [Translation](#translation) below.
- **Welcome page.** Launching with no file shows recent decks with New and
  Open, instead of reopening the last file or opening straight into a file
  chooser. *(Rory, 22 Dec: the app should not always reopen the last file;
  offer Open recent, with the list, and Start new.)*

**Fixes**
- **#28** Unreachable fallbacks for libadwaita older than 1.4, an uncalled
  `configure_logging()`, 21 unused imports. Add a CI check for unused imports.
- **#29** The final comment sweep: rewrite every comment still in the old
  history-telling style to the plain-language standard, and correct
  `CLAUDE.md`. If refactor Phase 8 is going ahead, history goes to
  `docs/decisions/`.
- ~~**#30** Version and licence stated in three places.~~ Shipped early in
  v1.1.2.
- **#28a** *(added 18 Dec)* CI uses `actions/checkout`, `upload-artifact` and
  `download-artifact` at v4, which run on the deprecated Node.js 20 (GitHub
  currently forces them onto Node 24). Move them to current majors in
  `flatpak.yml` and `tests.yml`. If GitHub stops forcing them sooner, pull
  this into the next release.
- **#28b** *(added 18 Dec)* `.gitignore` ignores every `*.sh`, so a new script
  under `build-aux/` is silently left out of a commit. Ignore only what is
  generated, and drop the need for `git add -f`.

---

## Translation

Translation is scheduled in **one release, v1.10**. Nothing before it adds
translation infrastructure, and there is no locale beyond the scaffold.

| Milestone | Release | What it includes |
|---|---|---|
| Strings marked for translation | v1.10 | `gettext` throughout the GTK frontend: every user-visible string wrapped. |
| Build support | v1.10 | meson `i18n` module, `po/POTFILES`, a generated `.pot` template. |
| Scaffold locale | v1.10 | One locale, to prove the pipeline end to end. |

Why: GNOME Circle expects a translatable app, and it opens Presence to
contributors.

Things to keep in mind when this starts:
- **The CLI and `slides/`** have no GTK, and the build warnings in
  `slides/diagnostics.py` reach both the CLI's stderr and the window's banner.
  Decide whether those sentences are translated and, if so, where `gettext` is
  set up for the CLI.
- **Refactor Phase 5a** (Blueprint) would move static UI strings into `.blp`
  files. If it lands first, those strings are marked `_("…")` in Blueprint and
  `POTFILES` lists the `.blp` files too.
- **Sentence case** is the house style for titles and labels (see `CLAUDE.md`);
  translators need the same rule written down.

---

## Found, not scheduled

- **Installing with meson adds no `presence` command**, so the menu entry it
  installs has nothing to start *(found 23 Dec)*. The Flatpak installs with
  pip and is not affected.
- ~~**Headings wrap early under negative `letter-spacing`.**~~ Worked around
  in 1.10.2 (PR #27): Presence writes the spacing in whole pixels. The bug is
  WeasyPrint's, so a theme that sets a fraction of a pixel still meets it
  (`THEME-CONTRACT.md`).
- ~~**The shortcuts window used a deprecated GTK component.**~~ It is an
  `Adw.ShortcutsDialog` since 23 Dec.
- ~~`Editor._get_line_text` reads a truly empty line as the *next* line's
  text, so the blank line above a `---` is tagged with it.~~ Fixed by refactor
  Phase 2: the bands and the divider tags come from the model's line numbers,
  and the line reader is gone.
- ~~Spell checking needs `libspelling` at run time, and whether the GNOME 50
  runtime ships it had not been checked.~~ It does not; the Flatpak builds it
  since 1.6.0.

## Relation to the refactor plan

`docs/REFACTOR-PLAN.md` is a separate, phased plan. The order, from the
review on PR #1: Phase 1 (golden-output tests) before v1.4, Phase 1b (app ID
rename) next, then the train continues and Phase 2 starts after v1.6.
Phases 1 and 1b were done on 17 Dec 2026 (PRs #3 and #4), so v1.4 is the
release that ships the new ID.
Phase 2 was done on 21 Dec 2026 (PR #11). **v1.7 comes next.** Phase 3 is a
spike that merges nothing to `main`, so it runs alongside the train rather
than in front of it; only Phase 4, which acts on its decision, competes with
a release for the same code.
Phase 3 was done on 22 Dec 2026 (`docs/decisions/0001-rendering-engine.md`).
Rory chose to stay on WeasyPrint and to evaluate the engine once a year, next in
December 2027. Phase 4 is now the cache work that note describes.
Phase 4 and Phase 5a shipped in 1.10.2. Phase 5 was done on 23 Dec 2026: no
module is over 600 lines, and the interface is in Blueprint. Phase 6 (syntax
read by the Markdown parser, `docs/SYNTAX.md`) was done the same day, and so
was Phase 7: meson names every module it installs, a release bumps two files,
and CI runs ruff and pyright. Phase 8 shortened `CLAUDE.md` and moved its
reasons to `docs/decisions/`. That was the last phase.
