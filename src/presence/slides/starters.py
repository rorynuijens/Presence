"""
starters.py — The decks File › New can start from.

Each starter is a short, real deck that shows the syntax by using it: ``---``
between slides, ``|||`` for two columns, ``^^^`` before the script and
``+++`` to hold part of a slide back.  A new writer learns the markers by
reading a deck rather than a cheat sheet.

They use only syntax Presence already understands, and every one of them
builds without a warning.  ``tests/test_starters.py`` checks both.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Starter:
    """One deck to start from: its id, its menu label and its Markdown."""

    key:   str
    label: str
    text:  str


BLANK = Starter("blank", "Blank", "")


TALK = Starter("talk", "Talk", """\
---
title: My talk
author: Your name
---

# My talk

Your name · the event

^^^

Everything below a ^^^ line is your script. Only you see it,
in the presenter view (F5).

---

## The one thing to remember

Say it in one sentence.

^^^

A slide is something the room looks at while you talk.
Keep it short; put the rest in the script.

---

## Three reasons

- The first reason
- The second reason
- The third reason

<!-- reveal: lists -->

^^^

The comment above shows these bullets one at a time.
Press the right arrow to bring in the next one.

---

## Before and after

Before

- What people do today

|||

After

- What changes

^^^

A ||| line splits a slide into two columns.

---

# Thank you

Questions?
""")


LECTURE = Starter("lecture", "Lecture", """\
---
title: Lecture title
author: Your name
---

# Lecture title

Course · week 1

---

## Today

1. Where we left off
2. The new idea
3. Worked example
4. Practice

---

## The new idea

A definition, written as plainly as you can.

+++

And why it matters.

^^^

A +++ line holds the rest of the slide back
until you press the right arrow.

---

## Worked example

```python
def mean(values):
    return sum(values) / len(values)
```

^^^

Code blocks are highlighted for you.
Name the language after the three backticks.

---

## Check your understanding

What is the mean of 2, 4 and 9?

+++

**5**

---

## Next week

- Read chapter 2
- Try the practice set
""")


WORKSHOP = Starter("workshop", "Workshop", """\
---
title: Workshop title
author: Your name
---

# Workshop title

What we will build together

---

## Plan

| Time  | Activity      |
|-------|---------------|
| 0:00  | Introduction  |
| 0:15  | Exercise 1    |
| 0:45  | Break         |
| 1:00  | Exercise 2    |
| 1:30  | Wrap-up       |

---

## Exercise 1

Goal: one sentence on what people will have made.

- Step one
- Step two
- Step three

<!-- reveal: lists -->

^^^

Leave this slide up while people work.
Walk the room.

---

## Exercise 2

You need

- What to bring

|||

You make

- What to hand in

---

## What we covered

- The first idea
- The second idea

Thank you
""")


STARTERS: tuple[Starter, ...] = (BLANK, TALK, LECTURE, WORKSHOP)

# What Ctrl+N opens: the deck a new window has always started from.
DEFAULT = TALK


def starter(key: str) -> Starter:
    """The starter called *key*, or the default one if there is none."""
    for s in STARTERS:
        if s.key == key:
            return s
    return DEFAULT
