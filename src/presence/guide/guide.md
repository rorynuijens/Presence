---
title: The Presence guide
author: Your name goes here
lang: en
theme: light
ratio: 16:9
footer: The Presence guide
---

# Welcome to Presence

You write plain text. Presence makes the slides.

^^^

This is a real presentation, and it is yours to try things in. Change a word
and watch the slide follow. Nothing you do here can break the guide: the
original stays safe, and you can open it again from the menu, or with F1.

The lines above the heading are settings. You can skip them for now.

The text you are reading now is the script of this slide. Your audience never
sees it. Read it along with each slide, because this is where the explaining
happens.

---

## How to use this guide

1. **Look left** at the small slides, and click one to go to it.
2. **Read the text** that makes that slide.
3. **Change something** and see what happens.

> [!tip]
> Every slide here is made with what it explains.

^^^

The slides are on the left, and your text is beside them. If you do not see
the slides, press F9.

Nothing needs saving while you try things out. If you want to keep your
version, press Ctrl+S and choose a place for it.

---

## What is in here

<!-- agenda -->

^^^

This list writes itself. The line with "agenda" in it is replaced by the
sections of the presentation. A section is a slide whose heading starts with a
single #. Add a section, and it appears here.

---

# The basics

A new slide, a heading and some words

^^^

A slide with one # heading starts a new section of your talk. All other
slides start with ##.

On the left, the slides of a section are set in under its first one. The small
arrow there folds them away.

---

## Three dashes make a new slide

```markdown
## My first slide

Some words.

---

## My second slide

Some more words.
```

^^^

Put three dashes on a line of their own, and the next slide begins. The first
button below the text does it for you.

You can also press + above the small slides. Right-click a small slide to
move, duplicate or delete it, or move the slide you are writing with Alt+Up
and Alt+Down.

---

## Give your words some weight

You type:

```markdown
**bold**
*italic*
~~crossed out~~
`code`
[a link](https://gnome.org)
```

|||

You get:

**bold**

*italic*

~~crossed out~~

`code`

[a link](https://gnome.org)

^^^

You do not have to remember these. Select a word and press Ctrl+B for bold or
Ctrl+I for italic, or use the last button below the text.

---

## Make a list

You type:

```markdown
- Bread
- Cheese
  - A soft one
  - A hard one

1. Slice
2. Stack
```

|||

You get:

- Bread
- Cheese
  - A soft one
  - A hard one

1. Slice
2. Stack

^^^

Start a line with a dash for a bullet, or with a number for a numbered list.
Two spaces in front make a list inside the list.

---

## Two marks for the title

### Three marks for a smaller heading

No mark for ordinary text. Leave an empty line to start a new paragraph.

```markdown
## Two marks for the title

### Three marks for a smaller heading

No mark for ordinary text.
```

^^^

The more # marks, the smaller the heading. One mark, #, is the biggest. Keep
it for the first slide and for the start of a section.

---

# Your script

What you say is not what you show

---

## Write what you will say

```markdown
## Our summer

We went to the sea.

^^^

Tell them about the ferry here.
Do not forget the seagull!
```

^^^

Everything below the three hats, ^^^, is your script. It is not on the slide.
You see it while you present, and nobody else does.

This is the best habit to learn in Presence: a few words on the slide, and the
story in the script. The time under the name of your presentation is worked
out from it, so you know how long you will be talking.

---

# More than words

Quotes, boxes, tables, charts and code

---

## Quote someone

> Brevity is the soul of wit.
>
> *William Shakespeare, Hamlet*

```markdown
> Brevity is the soul of wit.
>
> *William Shakespeare, Hamlet*
```

^^^

A line that starts with > is a quote.

---

## Make a box stand out

> [!note]
> A note, for something to keep in mind

> [!tip]
> A tip, for good advice

> [!warning]
> A warning, for something to watch out for

^^^

A box is a quote whose first line says what kind it is. There are six kinds:
note, info, tip, warning, caution and danger. Look at the text of this slide
to see how they are written.

---

## Compare things in a table

| Day      | Weather | Swim? |
|----------|:-------:|------:|
| Friday   | Cloudy  |    No |
| Saturday | Sunny   |   Yes |
| Sunday   | Sunny   | Twice |

^^^

The table button below the text makes an empty one for you, so you only have
to fill it in. The colons in the second line put a column in the middle, or to
the right.

---

## Turn a table into a chart

<!-- chart: bars -->
| Day      | Swimmers |
|----------|---------:|
| Friday   |       12 |
| Saturday |       31 |
| **Sunday** |     48 |

^^^

This is a table too. The line above it, with "chart: bars" in it, draws it as
bars. Change a number and watch the bar follow.

Sunday stands out because it is bold in the table. A single number can be bold
too, or the heading of a column.

Write lines instead of bars for something that goes up and down over time, or
shares for the parts of a whole. Leave the line out, and it is a table again.

---

## Say something about a chart

- Two lines of words or more, and the chart moves to their right
- The bars are stacked: each is made of two numbers, with the total on top

<!-- chart: stacked -->
| Day      | Children | Adults |
|----------|---------:|-------:|
| Friday   |        4 |      8 |
| Saturday |       13 |     18 |
| Sunday   |       22 |     26 |

^^^

Write stacked instead of bars, and give the table more than one column of
numbers. Leave out the words, and the chart takes the whole slide.

---

## Show some code

```python
def greet(name):
    """Say hello."""
    return f"Hello, {name}!"
```

^^^

Three backticks start a block of code, and three more end it. Write the name
of the language after the first three, and the code gets its colours.

Not a programmer? Then you can forget about this one.

---

# Pictures

Add one, and Presence finds it a place

---

## Drop a picture in the text

![A harbour with coloured houses and sailing boats](assets/harbour.jpg)

- Drag it from your files
- Or paste it
- Or use the picture button

^^^

A picture is one line of text. The words between the square brackets describe
it for someone who cannot see it, so do write them. The part between the round
brackets says which file it is.

Nothing on this slide says where the picture goes. Presence looked at the
words and at the picture, and decided.

---

## Two pictures, or more

![A harbour with coloured houses and sailing boats](assets/harbour.jpg)

![Green hills behind a forest](assets/hills.jpg)

![Six rowing boats, seen from above](assets/boats.jpg)

^^^

Add more pictures and they arrange themselves. Take one out, and see how the
other two move.

---

## Put it where you want it

![A lighthouse at sunset](assets/lighthouse.jpg){left}

Add a word between curly brackets:

`left` `right` `top` `bottom`

```markdown
![A lighthouse](light.jpg){left}
```

^^^

You do not have to type it. Click on the line of the picture in the text, open
the panel on the right with F10, and choose a position there. Presence writes
the word for you.

---

## Behind your words

![Green hills behind a forest](assets/hills.jpg){background opacity20}

The word **background** fills the slide with the picture. Add
**opacity20** to make it faint, so that your words stay easy to read.

^^^

The lower the number, the fainter the picture. The words lighten and darken
help too: use lighten behind dark words, and darken behind white ones.

---

![A harbour with coloured houses and sailing boats](assets/harbour.jpg){full}

^^^

Sometimes a picture says it all. The word "full" gives it the whole slide, and
leaves out any words.

---

## Change how a picture looks

![The harbour in black and white](assets/harbour.jpg){bw}

![The harbour in brown, like an old photo](assets/harbour.jpg){sepia}

![The harbour, blurred](assets/harbour.jpg){blur8}

![The harbour in blue](assets/harbour.jpg){tint-navy}

^^^

From left to right, and from top to bottom: bw, sepia, blur8 and tint-navy.
Your own file does not change, only what is on the slide.

The panel on the right, F10, has all of these when you click on the line of a
picture.

---

## All the words for a picture

| To choose    | Write one of                                         |
|--------------|------------------------------------------------------|
| Its place    | `left` `right` `top` `bottom` `background` `full`    |
| How it fits  | `cover` `contain`                                    |
| Which side   | `align-left` `align-right` `align-center` `align-top` `align-bottom` |
| Its colours  | `bw` `greyscale` `sepia` `blur` `lighten` `darken`   |
| A tint       | `tint-navy` `tint-#0a3d62`                           |
| How strong   | `opacity0` to `opacity100`                           |

^^^

You can use more than one: {left contain sepia}. The order does not matter.

Cover fills the space and may cut off the edges. Contain shows the whole
picture. When a picture is cut off, the "align" words say which side to keep.

---

# Shape your slides

Columns, steps and colours

---

## Two columns

Everything above the line goes left.

- This is the first column

|||

Everything below it goes right.

- This is the second column

^^^

Three upright bars, on a line of their own, split the slide in two. There is a
button for it below the text.

---

## Tell it step by step

First your audience sees only this.

+++

Then this appears.

+++

> [!tip]
> And now the ending, which nobody has read ahead.

^^^

Three plus signs hold back everything below them. When you present, the right
arrow brings in the next part.

---

## Bullets, one at a time

<!-- reveal: lists -->

- Say the first thing
- Then the second
- And finish with the third

```markdown
<!-- reveal: lists -->
```

^^^

With this line on a slide, its bullets come in one by one. You do not need any
plus signs.

To do it on every slide, write reveal: lists in the settings at the top of
your text. A slide with "reveal: none" then shows everything at once.

---

<!-- theme: dark -->
<!-- background: #12263a -->
<!-- number: off -->

## A slide with its own colour

This slide is dark blue, has light words, and does not show its number.

The three lines at the top of its text say so.

^^^

Lines between these arrows are for one slide only, and nobody sees them. Write
the colour as a code like this one, or as a name, such as darkgreen. The line
"theme: dark" makes the words light, so that you can read them on it. Take it
out, or write "theme: light", for the ordinary look.

Some themes have extra kinds of slide, such as one for a big quote. You choose
those with a line like "class: quote". The theme says which ones it has.

---

## Settings for the whole presentation

```yaml
---
title: Our summer
author: Kim
date: 21 June
theme: light
footer: Our summer by the sea
---
```

^^^

These lines go at the very top of your text. The author and the date are shown
on the first slide, and the footer on all the others.

Go to the top of this guide, and write your own name behind "author".

---

## All the settings

| Setting         | What it does                                     |
|-----------------|--------------------------------------------------|
| `title`         | The name of your talk                            |
| `author` `date` | Shown on the first slide                         |
| `footer`        | A line at the bottom of the slides               |
| `theme`         | The look of your slides                          |
| `ratio`         | The shape: `16:9`, `16:10` or `4:3`              |
| `logo`          | A small picture on every slide                   |
| `lang`          | The language you write in, such as `en` or `nl`  |
| `reveal`        | `lists` brings in every list bit by bit          |
| `remote_images` | `true` allows pictures from the web              |

^^^

You need none of these to begin. The theme, the shape and the logo are also in
the panel on the right. Press F10 to open it.

A logo has to be in the same folder as your presentation, so save that first.

---

## Choose another look

![Six rowing boats, seen from above](assets/boats.jpg){right}

1. Press **F10** for the panel on the right
2. Choose **Change…** beside the theme
3. Pick one you like

Your words stay the same.

^^^

Presence comes with a light and a dark theme, and you can install more from
the same place. Try the dark one now: the whole guide changes with it.

---

# On stage

Practise, present and share

---

## Present with F5

- The audience sees the slides
- You see your script, the next slide and the time

| Key       | What it does               |
|-----------|----------------------------|
| `→` `←`   | The next step, or back     |
| `G`       | All slides, to jump to one |
| `B` `W`   | A black or a white screen  |
| `L`       | Hold it to point           |
| `Esc`     | Stop                       |

^^^

With a second screen or a projector, the slides go there, and your script
stays with you. Try it now: press F5, and press Escape to come back.

To point at something, hold L and move the mouse over the slide in your own
window: the audience sees a red dot. To show a detail, drag over it there, and
it fills their screen. Escape shows the whole slide again.

---

## Practise with Shift+F5

![A lighthouse at sunset](assets/lighthouse.jpg)

You see your script, and Presence times every slide.

Your times then appear beside the small slides.

^^^

This is a good way to find the slide where you talk too long.

---

## Keep it, and hand it out

| You want                   | Choose                           |
|----------------------------|----------------------------------|
| One file, pictures and all | Save as, ending in `.pres`       |
| Something anyone can open  | Export, **PDF**                  |
| A web page                 | Export, **HTML**                 |
| A picture of every slide   | Export, **Images**               |
| Slides with your script    | Export, **Handout**              |
| Only your script           | Export, **Script**               |

^^^

The Export button is at the top right, next to the panel button.

If you save your presentation with a name that ends in .md, it is a plain text
file that opens in any text editor. Its pictures are then in a folder called
"assets" next to it.

---

<!-- skip -->

## A slide to keep behind your hand

You are looking at a slide that is not in the talk.

```markdown
<!-- skip -->
```

^^^

A skipped slide is not shown when you present, and it is not in what you
export. It is there for the question that may come: press G while you present,
and pick it.

Right-click a small slide to skip it, or to skip its whole section. To bring
this one back, take out the line at the top of its text.

---

## Now make your own

1. Press **Ctrl+N** for a new presentation
2. Write one idea on each slide
3. Put the rest in your script
4. Press **F5**

> [!tip]
> This guide is always there: press **F1**.

^^^

Forgotten how to write something? The panel on the right, F10, has a short
list under "Syntax reference". And Ctrl+? shows all the keys.

That is all there is to it. Have a good talk!
