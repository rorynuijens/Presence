# 0030 — Keys, names and the editor's look

**Written down:** 2026-12-23, from `CLAUDE.md` (refactor Phase 8); decided earlier, as each part was built. **Status:** in force.

**Keys follow GNOME.** Ctrl+P is Print, and Export PDF is the nearest thing to
it here. F5 presents, Shift+F5 rehearses, F1 opens the guide, Ctrl+? shows the shortcuts and
Ctrl+comma opens Settings. The shortcuts dialog lists every bound key.

**In a talk, `L` holds the pointer** (1.35), because no clicker is known to
send it. A clicker is a keyboard: Page Down, Page Up and `.`, for a black
screen, are what they send, so those work, and so do Home, End and the number
pad. All of them are in `presenter/keys.py`.

**The main menu is the last button of the header bar** (1.27), as in every
GNOME app. It does not repeat the Export button. What acts on the built PDF is
one submenu.

**The strip's keys are the text's.** Alt+Up and Alt+Down move a slide in both
(1.27), and the focus goes with the slide. The Menu key, Shift+F10 and a long
press open what a right click opens.

**In a narrow window the text keeps its room** (1.27). The strip becomes a
drawer first, and sooner while the inspector is open, because the inspector is
used together with the text. Only when those two do not fit either does the
inspector lie over the text. A change of width never opens or closes it.

**A window is named after its document** and nothing else, because the desktop
already shows which app it belongs to. Titles and labels are in sentence case.

**No colour says something alone** (1.32). The clock shows a warning sign when
the time is nearly up, and says so in words; a slide without notes says "no
notes" in its line; a mark on a thumbnail has its own background, because the
slide under it can have any colour. A slide in the strip is read out as one
sentence.

**Large text moves the layout, not the pictures** (1.32). The width at which
the strip becomes a drawer grows with the desktop's text size, but the strip
does not. Small text is sized in `em` or points, never in pixels.

**The editor follows the system's light or dark style.** Its two colour
schemes set no selection or cursor colour, so the user's accent shows.

**Slides are marked in the text, not in the margin.** A line above each slide
names it. The `---` stays visible and can be edited; hidden text would be
something the cursor falls into. The marks come from the model, so the editor
and the strip always count the same slides.

**A picture added to a deck is copied beside it**, under a name a picture tag
can hold. A pasted one gets an empty description with the cursor in it,
because only the writer knows what it shows.

**The app starts on a welcome page**, not in the last file. Only the first
launch opens the guide (0031).
