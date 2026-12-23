# 0027 — One setting, one home

**Written down:** 2026-12-23, from `CLAUDE.md` (refactor Phase 8); decided earlier, as each part was built. **Status:** in force.

**Context.** Theme, ratio and logo could be set both in the inspector and in
Settings. The document's own settings outrank the app's, so one of the two
controls often did nothing.

**Decision.**
- **Theme, ratio and logo are the document's.** The inspector changes them and
  writes them into a deck that names them. It shows what the document renders
  at, not what the app is set to. The app's values serve decks that say
  nothing.
- **An option given on the command line outranks the deck.** One not given is
  `None`, which leaves it to the deck.
- **Talk length and speaking rate are the app's**, in Settings only. One
  `PresentationPrefs` serves every window, and tells each about a change.

**Themes have one dialog and one editor.**
- Choosing and managing happen in the same dialog. A library of themes is not
  a setting.
- The editor is one form, not a wizard. The wizard reset the theme it was
  opened on, because its choices fired while it was being built.
- Saving starts from a copy of the theme's own folder, so its licence, fonts
  and unknown keys survive.
- Installing never replaces a different theme without asking.
- A deck can carry its theme. An installed theme with the same identifier
  wins, and opening a bundle offers to install, without a dialog.
- Caches are keyed on what the files hold, so an edited theme shows at once.
