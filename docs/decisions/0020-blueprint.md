# 0020 — Static interface in Blueprint

**Date:** 2026-12-23 (refactor Phase 5a). **Status:** in force.

**Context.** Every widget tree was built in Python, which is much of why
`theme_editor.py`, `presenter.py` and `editor.py` are so long. Phase 5 splits
those files, and needs somewhere for the static parts to go.

**Decision.** Static structure is written in Blueprint, in
`src/presence/ui/*.blp`. Python keeps handlers, saved values, and anything
dynamic or drawn. `settings_dialog.py` and `shortcuts.py` went first.

- **The compiled file lives in the package**, as
  `src/presence/presence.gresource`, not in `pkgdatadir` as the plan had it.
  The Flatpak installs with pip and meson is a second route, so one place
  that both install to means the app has one place to look.
- **A template loads the file itself**, through `resources.ui_path()`, not
  from `application.py`. `@Gtk.Template` reads it while the class is being
  defined, and a test or another module may import the class first.
- **The compiler is pinned in the Flatpak manifest**, although the GNOME SDK
  has one, because Blueprint is still 0.x. CI fetches the same version from
  the manifest with `build-aux/get-blueprint.sh`.
- **The shortcuts are an `Adw.ShortcutsDialog`**, since 23 December 2026. The
  phase itself kept the deprecated `Gtk.ShortcutsWindow`, because it changed
  nothing a person can see and the dialog looks different. The dialog needs
  libadwaita 1.8, so the window does too. `compile-ui.sh --strict` now allows
  no warning at all.

**Consequences.** Running the window from a checkout needs a compile step;
`build-aux/dev.sh` does it, and so does the test suite. GTK translates `.blp`
text through the C library, which uses the catalogue only when the system's
locale is installed and is not `C`, as for GTK's own text. The `_()` calls in
Python do not have that limit.

**Since Phase 5 (23 December 2026)** every static tree is in Blueprint. Three
things stay in Python on purpose: rows and swatches made from data, areas that
are drawn, and the editor's text view, which is GtkSourceView only where that
is installed. A widget of ours inside a template gets no constructor
arguments, so it is given its collaborators afterwards, through a method.
