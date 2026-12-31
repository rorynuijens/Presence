# Slide syntax

This is the full description of what Presence reads in a deck. A deck is a
Markdown file. Everything not listed here is ordinary
[CommonMark](https://commonmark.org) Markdown, plus tables with `|` and
`~~crossed out~~`.

`src/presence/slides/syntax.py` reads the marks and `tests/test_syntax.py`
holds it to this page. `src/presence/guide/guide.md` shows it all in use.

## Marks on a line of their own

| Line | What it does |
|---|---|
| `---` | Starts a new slide |
| `\|\|\|` | Starts the right-hand column |
| `^^^` | Starts the speaker notes; nothing below it is on the slide |
| `+++` | Holds the rest of the slide back until the next step |
| `<!-- agenda -->` | Is replaced by the deck's sections, as a numbered list |
| `<!-- skip -->` | Leaves this slide out of the talk |
| `<!-- skip: section -->` | Leaves out the whole section that starts at this slide |

The same rules hold for all of them:

- **The mark is the whole line.** Spaces after it do not matter, and up to
  three spaces before it do not either. `----`, `***` and `- - -` are not
  marks: they draw a line or underline a heading, as in any Markdown.
- **No blank line is needed around it.** `---` straight under a line of text
  starts a new slide; it does not turn that text into a heading. To underline
  a heading, use `#` marks or four dashes.
- **In code it is code.** Inside a code block, whether fenced with ` ``` ` or
  `~~~` or indented by four spaces, a mark is part of the example. That holds
  for a code block inside a list too.

Particular to each:

- `---`: slides with nothing in them are left out, so two in a row count as
  one. On the first line of a file it opens the settings block instead.
- `|||`: a slide has two columns when it holds exactly one, also beside a
  picture.
- `^^^`: when there are several, the first starts the notes and the others are
  left out of them.
- `<!-- agenda -->`: a section is a slide whose first heading has a single
  `#`. The cover, and slides that hold an agenda, are not sections.
- `<!-- skip -->`: a skipped slide is not in the talk, the exports, the agenda,
  the slide numbers or the time. It stays in the slide strip and in the
  presenter's grid (`G`), so it can still be shown when somebody asks. A deck
  with every slide skipped is not built.
- `<!-- skip: section -->`: a section ends where the next one starts. On a slide
  that starts none, nothing is skipped and Presence says so.

## The cover

The first slide is a cover when it holds one `#` heading and nothing else but
a smaller heading or a paragraph: no list, code, table, quote or picture. The
cover shows the `author` and `date` settings, and no footer.

## Pictures

    ![a red barn](assets/barn.jpg)
    ![a red barn](assets/barn.jpg){left contain sepia}

The words in the brackets describe the picture for someone who cannot see it.
They are never instructions. The address ends at a space or a closing
bracket, so it can hold neither. Write a space as `%20`: `my%20photo.png` is
`my photo.png`, unless there is a file really called `my%20photo.png`. A
`file://` address works too, for a picture the deck may read.

Without a `{…}` block, Presence places the picture from what else is on the
slide. The block goes straight after the tag, on the same line, and overrules
only what it names. Its words may be in any order, and one that Presence does
not know is ignored.

| Group | Words |
|---|---|
| Place | `left` `right` `top` `bottom` `background` `full` |
| Fit | `cover` `contain` |
| Alignment | `align-left` `align-right` `align-center` `align-top` `align-bottom` |
| Opacity | `opacity0` to `opacity100` |
| Tint | `tint-` and a colour: `tint-navy`, `tint-#0a3d62` |
| Filter, one of | `bw` `greyscale` `sepia` `blur` (or `blur1` to `blur20`) `lighten` `darken` |

`background` puts the picture behind the words. `full` shows it instead of
them.

A picture in a code block, between backticks, or written `\![…](…)` is shown
as text.

Older decks put words such as `|left|30` inside the brackets. They have no
effect and are left out of the description.

## Settings for one slide

An HTML comment at the start of a line, outside code. It is never shown.

| Comment | What it does |
|---|---|
| `<!-- theme: dark -->` | Shows this slide dark, or `light`, whatever the theme is |
| `<!-- class: quote -->` | Names the slide for a theme to style; several names are separated by spaces |
| `<!-- background: #0a3d62 -->` | Gives the slide a background colour |
| `<!-- number: off -->` | Shows no number here; the other slides keep counting |
| `<!-- reveal: lists -->` | Shows each outermost list item as a step |
| `<!-- reveal: none -->` | Shows everything at once, whatever the deck says |

## Charts

A comment right above a table draws that table as a chart. A slide can have
more than one.

    <!-- chart: bars -->
    | Year | Visitors |
    |------|---------:|
    | 2024 |      310 |
    | 2025 |      480 |

| Kind | What it draws | At most |
|---|---|---|
| `bars` | A bar for every number, standing up or, with long names, lying down | 24 rows, 4 columns of numbers |
| `stacked` | One bar for every row, made of its numbers, with their total | 24 rows, 4 columns of numbers |
| `lines` | A line for every column of numbers | 60 rows, 4 columns of numbers |
| `shares` | A ring, with each row as a part of the whole | 6 rows, 1 column of numbers |

- **The first column names the points.** Every other column is a series, and
  its heading is the name in the key.
- **Numbers are read as you write them**: `€ 1.200,50`, `12%`, `-4`, `1 000`.
  When `1.234` could mean two things, the other numbers in the table decide,
  and then the deck's `lang`. An empty cell is a gap.
- **What is bold stands out**, and the rest turns quiet: a number, a whole row
  by its name (`| **2025** | 480 |`), or a whole column by its heading. When
  everything is bold, nothing stands out.
- **A total** is written only when all the numbers have the same unit.
- **Two lines of words or more go on the left of a lone chart**, under the
  slide's heading, when both fit. One line stays above it. With `|||` you say
  yourself what goes where.
- **The colours are the theme's.** The numbers are on the chart or on its axis,
  and a screen reader gets the table.
- **A table that cannot be drawn stays a table**, and Presence says why.

## Links

A link goes to an internet address, an e-mail address or a phone number.
`www.example.org` gets its `https://`. A link to a file, such as
`[sheet](budget.xlsx)`, keeps its words but not its link: the file does not
travel with a PDF, and the link would show others where your folders are.

## Settings for the deck

A block of YAML at the very top, between two `---` lines. A block that YAML
does not read as `key: value` pairs is not settings, and stays in the deck. If
it looks like settings, Presence names the line that is wrong. A value reads as
you typed it, so `ratio: 16:9` and `date: 2026-03-01` need no quotes; a value
with a colon and a space in it does: `title: "Budget: 2027"`.

| Key | What it does |
|---|---|
| `title` | The name of the talk, in the PDF and the exports |
| `author`, `date` | Shown on the cover; the author also goes into the PDF |
| `lang` | The language, for spell checking and screen readers: `nl`, `en-GB` |
| `theme` | The theme's identifier |
| `ratio` | `16:9`, `16:10` or `4:3` |
| `logo` | A picture for every slide, relative to the deck; empty for none |
| `footer` | A line at the bottom of every slide but the cover |
| `custom_css` | A stylesheet to add, relative to the deck |
| `reveal` | `lists` to show every list item by item |
| `remote_images` | `true` to ask for pictures from the web. Presence asks you once per deck, naming the sites; `presence-cli` needs `--remote-images`. Addresses on this computer or its network are never used |

## Callouts

A quote that starts with one of these is drawn as a coloured box:
`[!note]`, `[!info]`, `[!tip]`, `[!warning]`, `[!caution]`, `[!danger]`.

    > [!tip]
    > Say this slowly.
