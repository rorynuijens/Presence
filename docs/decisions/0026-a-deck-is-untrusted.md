# 0026 — A deck is untrusted

**Written down:** 2026-12-23, from `CLAUDE.md` (refactor Phase 8); decided earlier, as each part was built. **Status:** in force.

**Context.** A deck, a bundle or a theme can come from someone else.

**Decision.**
- **What may be loaded** is decided by `SourcePolicy` in `sources.py`. A saved
  deck reads its own folder and the theme folders. A draft with no folder
  reads any local file, because the writer put it there. The policy's fetcher goes to every WeasyPrint call,
  so a theme's `url()` or an SVG cannot get round the check.
- **The deck asks for the web, and a person answers** (1.15). A deck that says
  `remote_images: true` used to have given itself permission, so a stranger's
  deck told their server the moment it was opened. Now the window asks before
  the first build, naming the sites, and `presence-cli` has `--remote-images`.
  The answer is for the sites that were named, those in a stylesheet included;
  a new one is asked about when it turns up. Yes is kept with the deck's path
  in `session.json`; no lasts until the deck is opened again.
- **This computer's network is never reached** (1.15), whoever said yes. A
  name can lead anywhere, so `web.py` looks it up, keeps the public addresses,
  and connects to one of those and not to the name, which could resolve
  differently a second time. A redirect goes through the same door. Proxies
  are not used, because a proxy does its own looking up. The price is that web
  pictures do not load where a proxy is the only way out.
- **How much a picture may unpack to** is limited to 75 million pixels, or
  300 MB (1.15). A file of 20 KB could take 2.6 GB. The limit is set in Pillow
  itself, because WeasyPrint opens pictures without asking us, and what is
  fetched may be 50 MB at most. Every limit is in `limits.py` (1.24).
- **How long it may take, and how much may come in** (1.24). A build that gets
  no further is ended (0033). A picture from the web has 30 seconds in all and
  50 MB; one render has three minutes and 200 MB for all of them together. The
  connection is cut when the time is up, because a socket's own time-out is per
  piece, and a byte a second never reached it.
- **What a picture may be** is a separate question. Pillow goes by a file's
  first bytes, and hands EPS to Ghostscript, which runs it
  (GHSA-r543-q48m-4c9j). `utils.open_picture()` opens `PICTURE_FORMATS` only.
  WeasyPrint 70 refuses EPS too, but that depends on import order.
- **Zips are checked before unpacking**: total size, number of entries, and
  names that climb out of the folder (`archive.py`). `open_zip()` turns every
  way a zip can be unreadable into one refusal with a reason (1.14).
- **A theme's picture loads nothing but installed themes' own files** (1.19).
  The theme editor's preview was a web view, with a content policy of its own.
  It is now drawn like any slide (`theme_sample.py`), so `SourcePolicy` holds.
- **Colours are parsed, not trusted.** `colours.safe()` accepts what
  `colours.parse()` can read, before anything is written into a stylesheet.
  It is the only definition of a colour, so every check agrees.
- **Settings are read as text** (1.13). `frontmatter.py` gives YAML no numbers
  or dates to build, a limit on nesting, and no references to lists, which
  grow tenfold per line. A block that breaks a rule stays in the deck.
- **A stylesheet stays inside its element** (1.20). `</style>` in a theme or a
  `custom_css` ended it, and what followed was part of the page, such as a
  redirect. `html.py` writes it as `<\/style`, which is the same to CSS.
- **`%20` is read once, in `SourcePolicy.as_named()`** (1.20), and the name it
  stands for is checked like any other, so it is no way out of the folder.
- **An exported HTML page** carries its pictures and fonts, read through the
  same policy. What was refused is reported.

**Consequences.** A policy lives for one render and remembers what it looked
up, so a file that moves between two renders is seen to move. A refused
picture is blanked before anything opens it, and the build says so.
