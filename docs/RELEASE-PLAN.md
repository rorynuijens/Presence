# Release plan, 1.33 to 1.42

**Drawn up:** 30 December 2026, against `0d5eea6`. **Status:** the releases,
their order and decisions 1 to 6 are agreed. Decisions 7 to 10 are proposals,
to be settled when their release starts.

Ten releases, and this time **new features**: the last two plans polished what
was there. Each release holds:

- **one theme**, in a few parts;
- **three bug fixes**, each about *security*, *memory*, *crashes*, *trust* or
  *fidelity*.

The bugs came from reading the source, then trying the suspects.
**Reproduced** means a script or a test window showed it on 30 December.
**Read** means the code says so and nobody has watched it happen; the first
step of such a fix is to reproduce it, and if that fails the fix is dropped.

Numbers carry on from the [last plan](RELEASE-PLAN-1.23-1.32.md): fixes at
#96, features and improvements at I64. They are permanent.

| Release | Name | What it brings | Fixes |
|---|---|---|---|
| 1.33 | Charts | A table drawn as bars, lines or shares | #96–#98 |
| 1.34 | Sections and skipping | Sections in the strip; skip a slide or a whole section | #99–#101 |
| 1.35 | In the room | A pointer and zoom on the audience's screen | #102–#104 |
| 1.36 | Charts, part two | What using them showed was missing | #105–#107 |
| 1.37 | Take it with you | PowerPoint export, with the script as notes | #108–#110 |
| 1.38 | Bring your slides | PowerPoint and OpenDocument import, as a draft | #111–#113 |
| 1.39 | Earlier versions | Look back at how a deck was, and restore it | #114–#116 |
| 1.40 | Video and sound | Clips on a slide, if a trial says it can be done well | #117–#119 |
| 1.41 | A proper front door | A website where the downloads are | #120–#122 |
| 1.42 | Settle | Only fixes | #123–#125 |

The first four are firm. The others may change places, or go, once charts,
sections and the pointer have been used in some real talks.

---

## 1.33 — Charts

*Released on 30 December 2026 (0035).*

    <!-- chart: bars -->
    | Year | Visitors |
    |------|---------:|
    | 2024 |      310 |
    | 2025 |      480 |

The first column names the points; every other column is a series. Another
program shows the same text as a table, and so does Presence when it cannot
draw it.

- **I64. Three kinds of chart.** `bars`, `lines` and `shares` (a ring). One
  comment above an ordinary table. `slides/syntax.py`, a new `slides/chart.py`
- **I65. In the theme's colours, and never by colour alone.** Values and names
  are written on the chart. A theme has two accents (`accent`, `accent2`), so
  further series need shades made from those, checked for contrast in all the
  city themes. First step: find out how WeasyPrint takes a colour in a
  drawing, because inline styles hold custom properties only (0004).
- **I66. A screen reader gets the table**, in the PDF and in the HTML.
- **I67. A table that cannot be drawn stays a table**, and the problem list
  says why: no numbers in a column, a share below zero, too many points. The
  same words in the window and the CLI (0007).

Presence draws charts itself. No library is added: size is what ruled out
maths (0018).

**Fixes**
- **#96 A pasted picture goes missing from a draft.** *Trust, reproduced.* A
  picture pasted into a deck that was never saved is kept in a cache folder.
  It is cleared after 30 days, even when a draft that is still there uses it.
  `session.py:380`
- **#97 A PDF tells where your files are.** *Trust, reproduced.* A link to
  something beside the deck, `[sheet](budget.xlsx)`, goes into the PDF as
  `file:///home/you/…/budget.xlsx`. It works for nobody else, and shows them
  your folders. `[site](www.example.org)`, without `https://`, does the same.
- **#98 A code block loses its first indent.** *Fidelity, reproduced.* When
  the first line of a block with a language is indented, that line moves left
  and the rest stays. `renderer.py:229`

## 1.34 — Sections and skipping

*Released on 30 December 2026 (0036).*

A section starts at a slide whose first heading has a single `#`. That is the
agenda's rule already (`Slide.section`, `model/deck.py`), so there is nothing
new to write. The cover and agenda slides are not sections.

- **I68. Sections in the strip.** Slides after a section's first one are
  indented under it. A section can be folded, with the mouse and the
  keyboard. A deck without sections looks as it does now.
- **I69. Skip a slide.** `<!-- skip -->` on the slide, or "Skip" in the
  strip's right-click menu, which writes that comment. The slide stays in the
  strip, dimmed and marked "skipped".
- **I70. Skip a whole section.** `<!-- skip: section -->` on its first slide,
  or "Skip section" in the same menu. On a slide that starts no section the
  problem list says so.
- **I71. What skipped means, everywhere.** Not in the talk's normal order, any
  export, the agenda, the slide numbers or the time estimate. **It does stay
  in the presenter's grid (G)**, marked, so it is there when a question comes
  up. Picking it shows it to the room; Next then goes on from where the talk
  was. So it is still built, and an export leaves its page out.

**Fixes**
- **#99 `my_file_name` in a heading becomes `myfilename`.** *Fidelity,
  reproduced* in the slide's name, which the strip, the agenda and the exports
  use. `2*3*4 = 24` becomes `234 = 24`. The slide itself is right.
  `splitter.py:144`
- **#100 A slide with a list is taken for a cover.** *Fidelity, reproduced*
  for the first slide, with a list written `1)` or indented by a space, code
  indented by four, and a table without a `|` in front. `SYNTAX.md` says none
  of these is a cover. `splitter.py:28`
- **#101 Notes change the numbering.** *Fidelity, reproduced.* A list in the
  cover's speaker notes makes the next slide "2 / 2" where it was "1 / 1". Two
  places decide what a cover is, and one of them reads the notes too.
  `model/deck.py:282`

## 1.35 — In the room

*Released on 31 December 2026 (0028, 0030).*

- **I72. A pointer.** Hold a key, or press a button, and move over the slide
  in the presenter window: a dot follows on the audience's screen.
- **I73. Zoom in.** Drag over a part of the slide and the room sees that part,
  sharp, because it is drawn again from the PDF. Escape shows the whole slide
  again, and does not end the talk while zoomed in.
- **I74. The presenter shows what the room sees**: the dot, and a frame around
  the zoomed part, as it does now for a blank screen (0028).

With one screen the audience view beside the presenter does the same. Nothing
is drawn on the slides and nothing is kept.

**Fixes**
- **#102 Slides can be blurred on a 4K projector.** *Fidelity, read.* The
  width to draw at is measured before the window is on its screen, and not
  again when it moves to another. `slideshow_window.py:236`
- **#103 Some keys and clickers do nothing.** *Trust, reproduced.* Home, End,
  the arrow keys and Page Down on the number pad, and `.`, which many clickers
  send for a black screen, are not in the list of keys.
  `presenter_window.py:42`
- **#104 A full disk can leave a talk half closed.** *Crashes, read.* On
  closing, a rehearsal's times are saved first. If that fails, the timer keeps
  running, the computer stays awake and the audience view stays open.
  `presenter_window.py:578`

## 1.36 — Charts, part two

*Settled after using 1.33, and released on 31 December 2026 (0035).* Units and a picture
beside a chart worked already.

- **I75. What was missed most.** Bold in the table stands out in the chart, and
  `stacked` draws bars made of parts. Not chosen: series in steps, and numbers
  from a CSV file.
- **I76. A chart beside words**, on its own when there are two lines or more.
- *Added:* a chart gets the height the theme's own headings leave it. In seven
  themes it could be clipped.

**Fixes**
- **#105 A quote inside a callout breaks it.** *Fidelity, reproduced.* The
  callout ends at the inner quote, and the text after it falls outside.
  `renderer.py:137`
- **#106 Two columns and a picture show `|||`.** *Fidelity, reproduced.* The
  mark is printed on the slide when it also holds a picture. `kinds/text.py:22`
  is the only arrangement that knows columns.
- **#107 A second theme with a Chinese name is refused.** *Fidelity,
  reproduced.* 北京 and 東京 both get the identifier `theme`, so installing the
  second says the first is already there. The same goes for any name without
  Latin letters. `theme_loader.py:508`

## 1.37 — Take it with you

For the organiser who asks for a PowerPoint file.

- **I77. Export to PowerPoint.** One picture per slide, exactly as Presence
  draws it, with its description. It is to show, not to edit, and the dialog
  says so.
- **I78. The script goes along as real speaker notes**, so PowerPoint's own
  presenter view works.
- **I79. The same from `presence-cli`**: `talk.pptx` as the output name.

A `.pptx` is a zip of XML, so the first step is to write one without a new
library and open it in PowerPoint, LibreOffice and Google Slides.

**Fixes**
- **#108 Old pictures stay behind.** *Trust, read.* Export 12 slides as
  images, delete two, export again: the folder holds 12, and the last two are
  from the old deck. `export_controller.py:358`
- **#109 Long code is cut off in the handout.** *Fidelity, reproduced.* A long
  line of code in the notes runs on past the edge of the paper.
  `handout.py:137`
- **#110 A comment in the notes is printed.** *Trust, reproduced.*
  `<!-- check this number -->` is shown in the teleprompter, counted as
  words and printed in the handout. Only the script export leaves it out.
  `script.py`, `script_export.py:39`

## 1.38 — Bring your slides

- **I80. Open a `.pptx` or `.odp` as a new, unsaved deck.** Headings, lists,
  tables, pictures and speaker notes come along. The design does not: the deck
  gets a Presence theme.
- **I81. Say what did not come along**, per slide, in the problem list: a
  diagram, an animation, a chart that is a picture.
- **I82. Hidden slides become skipped slides** (I69).

Such a file is as untrusted as a deck (0026): unpacked through `archive.py`,
its pictures through `open_picture()`, and its XML with a reader that refuses
entities.

**Fixes**
- **#111 Code in the notes ends too early.** *Fidelity, reproduced.* A block
  opened with four backticks closes at three. `script.py:189`
- **#112 `__init__` in the notes becomes `init`.** *Fidelity, reproduced* in
  the teleprompter and the handout. `script.py:60`
- **#113 Some descriptions disappear.** *Fidelity, reproduced.* A picture
  described as "cover", "background" or "42" has no description for a screen
  reader, because those words were settings long ago. `image_attrs.py:163`

## 1.39 — Earlier versions

- **I83. Look back.** Presence keeps the text at each save. A list, by day and
  time, shows the deck as it was, slides included.
- **I84. Restore it, or take one slide.** Restoring is one step that Undo
  takes back.
- **I85. It stays small and private.** Text only, in Presence's own folder,
  cleared after a time, with a way to delete it now. Never in the deck, or in
  a `.pres` that goes to someone else.

**Fixes**
- **#114 A draft's rehearsal goes to another deck.** *Trust, reproduced.*
  Rehearse a draft, do not save it, then open a file without times: the file
  gets the draft's times, on disk too. `rehearsals.py:33`
- **#115 Changing a setting changes too much.** *Fidelity, reproduced.*
  Choosing a theme removes a comment behind `theme: light  # for the client`.
  And with an indented `theme:` higher up in the block, the choice does
  nothing. `frontmatter.py:281`
- **#116 Save as leaves pictures behind.** *Trust, reproduced.* Pictures that
  the deck's own stylesheet uses are not copied to the new folder, and nothing
  says so. `bundle.py:89`

## 1.40 — Video and sound

A slide is a page of a PDF, and a PDF page does not move. So a clip has to be
laid over the slide while presenting, in exactly the right place.

- **I86. A trial first**, a few days at most, and thrown away after. Does a
  clip sit right at every ratio and screen size? Which formats play in the
  GNOME runtime? Is it safe to play a stranger's file in the window (0026)? Is
  there sound in the room and not twice? If the answer is no, it becomes a
  note in `decisions/` and this release holds the fixes.
- **I87. If yes: `![a wave](wave.mp4)`**, like a picture. It plays when the
  slide is shown, and the presenter window can pause it.
- **I88. A still in the PDF and every other export**, with the description.

**Fixes**
- **#117 The grid opens every picture at once.** *Memory, reproduced:* 177 MB
  for 120 slides, kept until the talk ends. `overview.py:62`
- **#118 The schedule misses its own end.** *Trust, reproduced.* Every slide
  is rounded to a second before adding up, so 100 slides planned for 3:00 end
  at 3:20. The pace beside the clock is measured against that.
  `script.py:319`
- **#119 Two slides with the same text share one time.** *Fidelity,
  reproduced.* Rehearsed at 10 and 30 seconds, both are kept as 30.
  `slides/rehearsal.py`

## 1.41 — A proper front door

Presence lives on its own Flatpak repository, not in a store, so its page has
to do what a store page does.

- **I89. A website at the address there is now**,
  https://rorynuijens.github.io/Presence/, where the install files stay as
  they are. What it is, new screenshots, and how to install and update it.
- **I90. The guide as a live example**: the deck and what comes out of it,
  side by side, made by `presence-cli` at each release so that it is never
  old.
- **I91. The same new screenshots in GNOME Software.**

It loads nothing from other sites and counts nobody.

**Fixes**
- **#120 A theme zipped on a Mac is refused.** *Fidelity, reproduced.* macOS
  adds a `__MACOSX` folder, and Presence then says the zip must hold a single
  folder. `theme_install.py:329`
- **#121 Four dashes under the settings leave one behind.** *Fidelity,
  reproduced.* With `----` as the last line of the block, the first slide
  starts with a loose `-`. `frontmatter.py:105`
- **#122 `--watch` misses half the deck.** *Trust, read.* It looks at the
  Markdown only, so a changed picture, stylesheet or theme is not built until
  the text changes too. `cli.py:237`

## 1.42 — Settle

No features. What the nine before it left unfinished, and these:

- **#123 A list button changes one line.** *Fidelity, reproduced.* Select
  three lines and choose Bullet list: only the first becomes one.
  `editor/actions.py:173`
- **#124 "No notes" disappears.** *Fidelity, reproduced.* After changing the
  speaking rate, or a rehearsal, the strip no longer marks slides without
  notes, until the next edit. Broken since 1.32. `sidebar.py:225`
- **#125 High contrast waits for the next talk.** *Fidelity, read.* Turning it
  on during a talk does not change the presenter window. `stage_style.py`

---

## Decisions

| | Release | Question | Answer | Changes |
|---|---|---|---|---|
| 1 | 1.33 | How does a chart get into a deck? | *Agreed.* As an ordinary table with a comment above it, drawn by Presence without a new library. | new note; 0018 stays |
| 2 | 1.34 | Where does a skipped slide still show? | *Agreed.* In the strip and in the presenter's grid; nowhere else. | 0028, new note |
| 3 | — | A phone as a remote? | *Agreed: no.* | — |
| 4 | — | Flathub? | *Agreed: not possible.* It does not accept AI-generated apps. | 0010 |
| 5 | 1.38 | Does an import keep the design? | *Agreed: no.* Text, notes and pictures only. | new note |
| 6 | 1.35 | Which key holds the pointer? | *Agreed.* `L`; no clicker is known to send it. Clickers with their own pointer keep working. | 0030 |
| 7 | 1.37 | Slides as pictures, or as text you can edit? | Proposed: pictures. Editable text would never look like the theme, and it is a second renderer to keep. | 0004 |
| 8 | 1.39 | How long are versions kept? | Proposed: every save of the last day, then one a day for 30 days. | 0025 |
| 9 | 1.40 | May a stranger's clip play in the window? | Open. The trial has to answer it. | 0026 |
| 10 | 1.41 | Does the website change between releases? | Proposed: no. It goes out with a tag, like everything else there. | 0010 |

## Rules for every release

- **A feature is one thing to learn.** Something written in the deck stays
  readable in any Markdown program, and goes in `SYNTAX.md` and the guide.
- **The window and the CLI do the same with a deck**, and say the same about
  its problems.
- **A deck that uses none of it comes out as before.** The golden tests stay
  the same; one that has to change gets its reason in the PR.
- **No new library without its size** in the Flatpak, measured, in the PR.
- **New interface is looked at**, in light and dark, wide and narrow, in
  English and Dutch, with the keyboard only, and held against the HIG.
- **Every fix gets a test that fails without it.**
- **Security and loss of work jump the queue.** A new one goes out as a point
  release.
- **Wait for the "Tests" run to finish** before merging, not only for the
  Flatpak build.
- **The plan has an order, not dates.**

## Looked at and left out

- **A phone as a remote**, and **Flathub**: decisions 3 and 4.
- **A chart editor.** The table is the editor, and a table editor was decided
  against (0012).
- **Reading chart data from a spreadsheet.** Pasting a table is enough to
  start with. Looked at again for 1.36, and not missed.
- **Drawing on slides during a talk.** The pointer and zoom come first.
- **Maths.** Still no (0018).
