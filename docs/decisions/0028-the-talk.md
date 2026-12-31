# 0028 — The talk's two windows

**Written down:** 2026-12-23, from `CLAUDE.md` (refactor Phase 8); decided earlier, as each part was built. **Status:** in force.

**The room sees pages of the built PDF**, drawn as pictures before they are
needed. There is no browser and no JavaScript. Only the page on screen and the
next one are kept (1.18), as textures and not as PNG: making and reading a PNG
took longer than drawing the page. The presenter's pictures of reveal steps are made in
the same way, by the same class (`drawn_pages.py`, 1.28). A jump draws its own page, in about a tenth
of a second at 4K.

**Neither window moves itself when a screen is plugged in or out.** Making a
window fullscreen again just as its screen changes races with the compositor,
and that crashed the app. The swap button moves the audience view when asked.

**Name the screen, do not move the window.** `fullscreen_on_monitor()` works
on Wayland and X11. A bare `fullscreen()` leaves the choice to the compositor,
which picks the screen the window is already on. The target is worked out from
the main window, because the presenter is too new to know its own.

**With one screen**, the audience view is an ordinary window beside the
presenter. Wayland lets an app size a window, not place it. Both ask for half
the screen before they are shown (1.27): at their usual size they nearly fill
a small one, and the desktop then maximises them. The presenter fits in 640
pixels, by leaving out what is said elsewhere.

**Closing the audience view does not end the talk.** The window is only hidden,
the presenter says so in a banner, and its button brings it back (1.18, 1.28).

**Closing the deck does not end the talk either.** Quitting does, by closing
the presenter, so that a rehearsal keeps its times (1.28).

**The presenter always says when the screen is blank** (1.28), because the
speaker faces the room. The first move, by key or by button, only brings the
slide back; picking a slide goes there. Every way to show a slide passes
through `_go_to_stop()`, which forgets the blank.

**The presenter**
- Rests between two seconds: no frame callback, and nothing set that did not
  change (1.18).
- Has a header bar like any window. It is always dark, for a dark room, and
  so are its menu and its banner.
- Keeps in the header only what is needed during the talk (1.28): the way back
  and forward, the overview, the clock and the pace, blank and pause. The rest
  is in the menu. The time on a slide is above its picture, and the time of
  day beside the dots. No button ends the talk, because closing the window
  does.
- Colours the clock only against a target (1.28): in the last five minutes, or
  the last quarter of a talk shorter than twenty.
- Keeps the session awake while it is open.
- Reads its time off a clock. Counting timer ticks lost time.
- Gets every key, whichever of the two windows has the focus, because a
  clicker sends to the focused one.
- Never walks into a skipped slide, but can show one from the overview (0036).
- Counts in stops, one per reveal step, for the advance key. Everything that
  describes the talk counts slides. Down and Up move by slide.

**The room can be shown where to look** (1.35). The speaker points at, and
drags over, the picture of the slide in the presenter; a dot, or that part of
the slide, shows in the room. Nothing is drawn on the slide or kept.
- The part is exactly what was dragged over, in any shape, with black around it
  (1.35.1). In 1.35.0 it kept the slide's shape, and took in more than was
  asked for. It is drawn again from the PDF, so it is sharp. The presenter keeps showing the whole slide, with a frame around what
  the room sees and the rest darker.
- Any move shows the whole of the slide it goes to. Escape lifts a blank
  screen first, then the zoom, and only then ends the talk.
- The dot is drawn as shapes and not with cairo, which would send the whole
  screen to the graphics card at every step. It has a white and a dark edge,
  to stand out on any slide.
- Nothing shows in the presenter that the room does not see: no dot on a blank
  screen, or outside the part.

**Pages are drawn for the screen the window is on** (1.35), measured again
whenever that changes. A window opens before the desktop has put it on one.

**What can fail comes last when a talk ends** (1.35). A rehearsal's times are
saved after everything is closed, and a full disk is told in the main window.

**A crossfade is a setting**, and the system's reduced-motion setting always
wins.

**A rehearsal** opens the presenter alone. Reset starts its measurements again. Times are filed under the slide's
own text, so a moved slide keeps its time, and are shown beside the estimate
(0011), not instead of it. They are kept in the app's data, not by the deck.
