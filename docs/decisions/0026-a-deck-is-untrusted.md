# 0026 — A deck is untrusted

**Written down:** 2026-12-23, from `CLAUDE.md` (refactor Phase 8); decided earlier, as each part was built. **Status:** in force.

**Context.** A deck, a bundle or a theme can come from someone else.

**Decision.**
- **What may be loaded** is decided by `SourcePolicy` in `sources.py`. A saved
  deck reads its own folder and the theme folders. A draft with no folder
  reads any local file, because the writer put it there. The web needs
  `remote_images: true`. The policy's fetcher goes to every WeasyPrint call,
  so a theme's `url()` or an SVG cannot get round the check.
- **What a picture may be** is a separate question. Pillow goes by a file's
  first bytes, and hands EPS to Ghostscript, which runs it
  (GHSA-r543-q48m-4c9j). `utils.open_picture()` opens `PICTURE_FORMATS` only.
  WeasyPrint 70 refuses EPS too, but that depends on import order.
- **Zips are checked before unpacking**: total size, number of entries, and
  names that climb out of the folder (`archive.py`). `open_zip()` turns every
  way a zip can be unreadable into one refusal with a reason (1.14).
- **The theme editor's preview loads nothing** (1.14). It is a web view, so
  `SourcePolicy` does not reach it: a content policy, a refusal to follow any
  link, and CSS that cannot close its own `<style>` do.
- **Colours are parsed, not trusted.** `colours.safe()` accepts what
  `colours.parse()` can read, before anything is written into a stylesheet.
  It is the only definition of a colour, so every check agrees.
- **Settings are read as text** (1.13). `frontmatter.py` gives YAML no numbers
  or dates to build, a limit on nesting, and no references to lists, which
  grow tenfold per line. A block that breaks a rule stays in the deck.
- **An exported HTML page** carries its pictures and fonts, read through the
  same policy. What was refused is reported.

**Consequences.** A policy lives for one render and remembers what it looked
up, so a file that moves between two renders is seen to move. A refused
picture is blanked before anything opens it, and the build says so.
