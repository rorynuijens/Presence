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
- **A choice has one place to go** (1.19). A theme or ratio chosen for a deck
  that names one used to become the app's as well, and changed every deck that
  names none. Now the deck takes it, as it does the logo, or else the app does.
- **An option given on the command line outranks the deck.** One not given is
  `None`, which leaves it to the deck.
- **Talk length and speaking rate are the app's**, in Settings only. One
  `PresentationPrefs` serves every window, and tells each about a change.
- **The editor's settings, and the app's own theme, ratio and logo, are one
  `EditorPrefs`** (1.26), for the same reason. Three classes used to save them,
  each from its own window's copy, so a font size changed in one window brought
  back the theme another had just replaced. Only `prefs.py` saves them now.
  - A deck that names no theme is shown in the new one in every window, but
    only the window the choice was made in builds. The others say the PDF is
    out of date.
  - Focus mode is a mode: each window has its own, and the last one used is how
    the next window opens.
- **When the PDF is rebuilt is on the Presentation page** (1.26). It says
  nothing about the editor, where it used to be.

**Themes have one dialog and one editor.**
- Choosing and managing happen in the same dialog. A library of themes is not
  a setting.
- The editor is one form, not a wizard. The wizard reset the theme it was
  opened on, because its choices fired while it was being built.
- Saving starts from a copy of the theme's own folder, so its licence, fonts
  and unknown keys survive.
- Installing never replaces a different theme without asking. A replacement is
  complete before the old one moves aside, and a failed swap puts the old one
  back (`files.swap_folder`, 1.19).
- Closing the editor asks when something was changed, as a document does (1.19).
- A theme is shown on a real slide, in the chooser and in the editor, drawn by
  the code that draws the strip (1.19). Two blocks of colour and a web view
  showed neither its fonts nor its arrangement. The pictures are kept per theme
  and per ratio.
- A `theme.json` with the wrong kind of value is refused with the name of the
  key. An empty (`null`) value is the default (1.19).
- A deck can carry its theme. An installed theme with the same identifier
  wins, and opening a bundle offers to install, without a dialog.
- Caches are keyed on what the files hold, so an edited theme shows at once.
