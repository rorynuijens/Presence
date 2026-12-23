# 0019 — The window is translated; the library is not

**Date:** 2026-12-22. **Status:** in force. Shipped in v1.10.

**Context.** Presence's interface was English only. Its words come from two
places: the GTK frontend (`src/presence/*.py`), and the library under
`slides/` and `model/`, which both the window and `presence-cli` use. The
library writes the sentences a build has to say (`diagnostics.py`), the
starter decks, and the script export's labels.

**Decision.** The window is translated with gettext. Every piece of interface
text in the frontend goes through `presence.i18n._()` or `ngettext()`. The
library stays English: the CLI and the window must say the same thing about
the same deck, and a warning in two languages would make a bug report hard to
match to the code. Dutch is the first language, complete, and reviewed by a
native speaker before each release that changes it.

**Consequences.**
- A build's warnings, the starter decks and the script export are English in
  every language. Changing that means a new note that answers the CLI.
- `po/POTFILES` lists the frontend files; `build-aux/update-translations.sh`
  refreshes `po/presence.pot` and each language. `test_translations.py` fails
  when a string is unmarked, when the template is stale, or when a language is
  incomplete or drops a `{placeholder}`.
- The Flatpak installs with pip, so meson's i18n module does not run there;
  `build-aux/compile-translations.sh` compiles the catalogues instead.
  `presence.i18n` finds them in `share/locale` beside the installed package.
- The manifest sets `"separate-locales": false`. Without it flatpak-builder
  moves the catalogues into a `.Locale` extension, which the bundle and the
  repository leave out; 1.10.0 shipped in English only for that reason.
  `build-aux/check-bundle.sh` checks every bundle CI builds.
