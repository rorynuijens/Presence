# 0010 — Distribution: a tag-only Flatpak repository

**Date:** 2026-10-07, live since v1.1.1 (2026-10-09). **Status:** in force.

**Decision.**
- GitHub Actions (`.github/workflows/flatpak.yml`) builds the Flatpak on every
  push to `main` and every PR.
- Only a `v*` tag publishes. It attaches the bundle to that tag's GitHub
  Release and runs `build-aux/publish-repo.sh`, which builds a fresh signed
  repository deployed to https://rorynuijens.github.io/Presence/. GNOME Software
  updates from it.
- `main` is never published.

**Why a fresh repository per release.** No pruning is needed, and clients
update from it without trouble.

**Consequences.**
- The GitHub Release must exist before the roughly ten-minute build finishes,
  so create it right after pushing the tag.
- A release bumps the version in `pyproject.toml` and the metainfo;
  `tests/test_version.py` checks they agree. meson reads `pyproject.toml`.
- Flathub is deferred. The blocker was the app ID `io.gitlab.gtk4_apps1.Presence`,
  which claimed a GitLab namespace. Since 1.4.0 it is
  `io.github.rorynuijens.Presence`, the form Flathub requires (0000).
