# 0011 — Timing comes from the script

**Date:** 2026-07-31. **Status:** in force.

**Context.** Presence estimated talk length in more than one way, and the strip,
the header and the presenter disagreed.

**Decision.** A slide's time is measured from its speaker script (the `^^^`
notes), not from the words on the slide, because what takes time is what is
said. A slide with no script falls back to its own text, at a configurable
words-per-minute rate (`slides/script.slide_timing()`). The strip, the header subtitle and
the presenter all quote that one number. The only deliberate difference: with
a target duration set, the presenter scales its schedule to fit it.

**Consequences.** Rehearsal timings (roadmap v1.5) are meant to replace this
estimate with a measurement.
