# 0000 — The application ID

**Date:** 2026-11-29 (decided), 2026-12-17 (done). **Status:** in force.
Phase 1b of `docs/REFACTOR-PLAN.md`.

**Context.** Presence shipped as `io.gitlab.gtk4_apps1.Presence`, which names
a GitLab namespace the project no longer lives in. Flathub requires a
GitHub-hosted app to be `io.github.<user>.<App>`, and the ID is about to end
up in GResource paths (Phase 5a), so every month it stayed made the rename
more expensive. Few installs existed: the README still said not to install.

**Decision.** The ID is `io.github.rorynuijens.Presence`, from 1.4.0. It is
written once, in `src/presence/app_id.py` (with `RESOURCE_BASE`, the
GResource prefix), and every file named after it was renamed.

**Migration.** Three things move an existing install across, and the old ID
appears nowhere else:
- the desktop file's `X-Flatpak-RenamedFrom=`, so Flatpak and GNOME Software
  treat the two as one app;
- the metainfo's `<replaces>` and `<provides>`, for the same reason in
  AppStream;
- `build-aux/publish-repo.sh` publishes the old ref as end-of-life with a
  rebase to the new ID (`flatpak build-commit-from --end-of-life-rebase=`).
  The repository is rebuilt from scratch on every release, so without this
  the old ref would vanish and strand every install.

On its next update an install under the old ID switches itself to the new
one, and on first run Flatpak moves `~/.var/app/<old-id>/` to the new ID,
leaving a symlink behind. That folder holds the session. Installed themes and
recovery files were never under the ID: the manifest grants
`xdg-data/presence`, which Flatpak mounts over the app's own `data/presence`,
so both live in the host's `~/.local/share/presence` whatever the ID.

Checked by hand on 2026-12-17, in a scratch Flatpak installation with its own
home: v1.2.0 installed from a test repository under the old ID, with a
session, a theme and a recovery draft written through its own paths; the
repository republished by the new `publish-repo.sh`; `flatpak update`
reported the old ID end-of-life, installed the new one and removed the old;
on first run the new ID had all three. A fresh install of the new ID from the
same repository opened its window.

**The third step was dropped on 23 December 2026**, after the
thirteen releases from 1.4.0 to 1.11.0 had carried it. From the next release the
repository no longer holds the old ref. An install that is still on the old
ID then stops getting updates and does not move by itself; its owner installs
Presence again from the page. Themes and recovery files are still there, as
they were never under the ID. The desktop file's and the metainfo's lines
stay.

**Consequences.**
- `tests/test_app_id.py` fails if the old ID appears outside those lines
  (and `docs/`, which records history), and if the ID-named files, the
  manifest, `APP_ID`, the desktop file and the metainfo disagree.
- Installs made outside Flatpak keep their state under `presence/` in the
  XDG folders, which never had the ID in it, so they need nothing.
