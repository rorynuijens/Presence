# 0022 — How the tests run, and where

**Written down:** 2026-12-23, from `CLAUDE.md` (refactor Phase 8); decided earlier, as each part was built. **Status:** in force.

**Debian and Ubuntu packages**, for the Fedora list in `CLAUDE.md`:

```bash
sudo apt install python3-venv python3-gi python3-gi-cairo gir1.2-gtk-4.0 gir1.2-adw-1 \
                 gir1.2-gtksource-5 gir1.2-poppler-0.18 libpango-1.0-0 libpangoft2-1.0-0 \
                 blueprint-compiler libglib2.0-dev-bin
```

The CLI and `slides/` need only Pango. Where the Blueprint compiler is
missing, `build-aux/compile-ui.sh` uses the GNOME SDK's.

**Widget tests are real, and never show a window.** The suite once set
`GDK_BACKEND=offscreen`, which GTK 4 no longer has: `Gtk.init_check()` still
succeeded and the first widget crashed, which looked like a limit of GTK 4.
Without that setting widgets can be built and driven anywhere there is a
display. A window is not visible until something calls `present()`, so no test
does; a class that presents a window of its own is tested with that part
replaced.

**Tests stay out of the user's data.** `isolated_session` applies to every
test, because building a `MainWindow` writes the session file. `app_factory`
gives each application its own ID, and stops every window's settle clock
afterwards: a window left open went on rendering inside later tests.

**A stand-in window is still the right tool for controller logic.** It needs
no display, and a stand-in that has to grow shows a controller reaching for
more than it should.

**In a container** the suite needs a privileged one. GdkPixbuf decodes
pictures in a bubblewrap sandbox, which cannot start otherwise, and every
picture then comes back empty.

**The CLI is also tested where PyGObject is not installed.** That is the only
way to know it never imports GTK, and it once did, through
`presence/__init__.py` and the theme loader.
