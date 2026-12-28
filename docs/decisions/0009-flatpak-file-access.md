# 0009 — Flatpak file access: four folders, not home

**Date:** 2026-09-02. **Status:** in force.

**Context.** When a Flatpak app opens a file in a folder it cannot write to,
the file chooser returns a document-portal path (`/run/flatpak/doc/<id>/…`).
Nothing can be created next to it, so copying a picture into `assets/` beside
the deck always failed, and the picture was never the reason.

**Decision.** Documents, Downloads, Desktop and Pictures are read-write.
`--filesystem=home` was offered and declined: a deck elsewhere cannot have
pictures written beside it, and that is the accepted cost of keeping dotfiles
out of reach. The app also never runs anything on the host: opening a PDF goes
through the OpenURI portal.

**Consequences.**
- `tests/test_flatpak_permissions.py` and `tests/test_sandbox_escape.py` pin
  both rules. Presence does start its own Python again, inside the sandbox, to
  draw slides (0033).
- Never write a portal path into a saved document. It belongs to one run of
  the app, and the tag breaks on the next open. `app_utils.is_portal_path()`
  recognises one.
- Never write under another name than the one that was chosen there. The portal
  takes such a file, keeps it hidden under a temporary name, and reports no
  error (1.25).
