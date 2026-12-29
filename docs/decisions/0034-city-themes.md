# 0034 — The city themes

**Date:** 2026-12-29 (1.29.1). **Status:** in force.

Twenty themes named after places come with Presence. They are ordinary theme
packages in `src/presence/city_themes/`, one folder per theme, named after its
identifier. Themes with another kind of name are not shipped.

**A user's theme wins.** A city theme only fills a gap, unlike Light and Dark,
which cannot be replaced (`light-2`). People had some of these themes before
they were shipped, and a deck must not change its look because of an update.
Uninstalling theirs gives ours back.

**Licences.** The themes are under CC0 1.0. Each package has
the text in `LICENSE.txt`, and the licence of each font in `fonts/OFL-*.txt`.

**What a shipped theme must keep to.** A city's name says what a theme looks
like, and is low risk. These are not:

- *Fonts.* The Open Font License does not let a changed font keep a reserved
  name, and leaving out letters is a change. Lato, Playfair Display, Libre
  Baskerville, Federo, Plex and Liberation are the original, complete files.
- *Landmarks and logos.* The Sydney Opera House's likeness needs a licence, so
  Sydney is a headland and a yacht. No city logo, slogan or brand is used.

This was research, not legal advice, and no trademark register was searched
city by city.
