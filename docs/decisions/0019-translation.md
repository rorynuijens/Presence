# 0019 — The window is translated; the library is not

**Date:** 2026-12-22, changed 2026-12-30 (1.32). **Status:** in force.

**Context.** Presence's interface was English only. Its words come from two
places: the GTK frontend (`src/presence/*.py`), and the library under
`slides/` and `model/`, which both the window and `presence-cli` use. The
library writes the sentences a build has to say (`diagnostics.py`), the
starter decks, and the script export's labels.

**Decision.** The window is translated with gettext. Every piece of interface
text in the frontend goes through `presence.i18n._()` or `ngettext()`. The
library looks nothing up and writes English. Dutch is the first language,
complete, and reviewed by a native speaker before each release that changes it.

**What a build says is translated by the window** (1.32). Until then a Dutch
window explained a problem in English, right where help was needed. Now the
library says what is wrong and with what: a `Message` (`slides/message.py`) is
the English sentence, and also remembers its template and what was filled in.
`presence.i18n.said()` puts it together again in the window's language. The
CLI prints the string as it is. So both still report the same problems, from
the same `diagnostics.py`, and a bug report can be matched to the code through
the catalogue.

**Consequences.**
- The CLI, the starter decks and the script export are English in every
  language. So is what another library or the system says inside a sentence.
- A sentence for a person in `slides/` is a `Message`, or `Counted` when its
  form depends on a number, with the text written out in the call: xgettext
  reads it there. An error meant for a person is raised with one.
- A `Message` cut up or joined with `+` is a plain string, in English. Use
  `Joined` for a list, and `said()` before anything else is done with it.
- `po/POTFILES` lists the files with text to translate; `build-aux/update-translations.sh`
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
