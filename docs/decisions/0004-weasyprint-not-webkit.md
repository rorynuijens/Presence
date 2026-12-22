# 0004 — Stay on WeasyPrint; themes own the arrangement

**Date:** 2026-09-01. **Status:** in force. Re-examined with measurements in
[0001](0001-rendering-engine.md) (2026-12-22), which keeps it and schedules a
review once a year.

**Context.** The goal was iA Presenter-style themes that own how a slide looks,
not just its palette and fonts. Switching the render engine to WebKit was
considered as the way to get there.

**Decision.** Stay on WeasyPrint. Python keeps *classification* (`layout.py`
decides text / bleed / single / pair / gallery and publishes `data-layout`,
`data-text`, `data-images`, `data-shapes`); the theme keeps *arrangement*,
through rules that read custom properties rather than inline styles.

**Why.**
- `pagination.py` reads the fold, the page each slide starts on, and the
  overflow warnings straight off WeasyPrint's in-process box tree. WebKit would
  lose that.
- `presence-cli` imports no GTK, and needs an engine that runs headless.
- The gap was effects (shadow, blur, blend), not layout. WeasyPrint does
  flexbox, grid, transforms and every selector including `:has()`.
- The slideshow previously moved *off* a browser view because display hotplug
  crashed it (RHBZ #1386948/#1390607).

**Consequences.** `THEME-CONTRACT.md` is the measured statement of what a theme
can do. "A lone picture goes beside the words" is now a default that a theme
may override.
