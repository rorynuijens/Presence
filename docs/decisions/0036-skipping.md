# 0036 — Sections, and slides that are skipped

**Date:** 2026-12-30 (1.34). **Status:** in force.

**A section is what the agenda lists**: it starts at a slide whose first
heading has a single `#`, unless that is the cover or holds an agenda. There is
nothing new to write. `Deck.section_starts` is the one answer, for the strip
and for skipping.

**Skipping is written in the deck**, as `<!-- skip -->` or
`<!-- skip: section -->` on a line of its own. It is for backup slides, and for
giving a shorter version of a talk.

**A skipped slide shows in two places**: the strip and the presenter's grid.
It is not in the talk's order, any export, the agenda, the slide numbers or the
time. In the grid, because a backup slide is there for the question that may
come. From one, Next goes on after the slide the talk was at, and Back returns
to that slide.

**It is still built, and nobody gets it by accident.** The build lays out every
slide and puts the skipped ones last. A theme that counts slides then counts
the talk's, and each slide of the talk is on the same page with or without
them. Two PDFs come of that one layout when something is skipped: the one
beside the deck, which every export copies, has no skipped slide, and the
presenter's own (`BuildCoordinator.stage_pdf`), in the cache, has them all.
The PDF beside the deck is what people mail, so it could not hold them.

**Two ways of counting.** The strip and the problem list count the slides of
the deck, because they are about the text. The slides themselves, the presenter
and the exports count the talk.

**Folding is not saved.** It belongs to looking, not to the deck. Whatever the
writer moves, adds or drops into a folded section unfolds it, so that nothing
seems to vanish.
