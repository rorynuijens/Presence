# 0031 — The guide

**Date:** 2026-12-25. **Status:** in force.

**Context.** A new user met an empty welcome page and a syntax list in a
panel. Nothing showed what a slide could be.

**Decision.** Presence ships a deck that explains itself, `src/presence/guide/`.
It opens by itself **the first time Presence runs**, and after that from the
menu, the welcome page and F1. Every later launch starts on the welcome page
(0030).

- **First means a computer without a session file.** Someone who updates has
  one, and is not interrupted. Starting with a file the first time keeps the
  guide for the next launch without one.
- **It opens as an unsaved deck**, never as the installed file, which is
  read-only in the Flatpak. The reader can change anything, and Save asks
  where.
- **An unsaved deck reads relative addresses from the guide's folder.** It has
  no folder of its own, so such an address can mean nothing else. Nothing has
  to remember that a deck came from the guide, so its pictures also survive a
  restored draft and slides copied into another new deck. Saving copies the
  ones in use.
- **It names everything in `docs/SYNTAX.md`** except `custom_css`. Making
  themes is advanced use and is left out. `tests/test_guide.py` compares the
  two, so new syntax has to be added to the guide.
- **It has to look right in both built-in themes**, because it invites the
  reader to try the other one.
- **It is in English**, like the starter decks and everything in `slides/`.
- **F1 opens it.** F1 is Help, and showed the shortcuts only while there was no
  help. Those keep Ctrl+?.

The pictures were drawn for it, so they carry no licence of anyone else.
