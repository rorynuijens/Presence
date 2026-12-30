# Decisions

One short note per decision that shapes Presence: the context, what was
decided, and what follows from it. A note records why something is the way it
is, so a later change can argue with the reason instead of rediscovering it.

- Numbers are permanent. `0001` (rendering engine) is reserved by
  `docs/REFACTOR-PLAN.md`.
- A decision that is reversed is not deleted. Add a new note, and mark the old
  one **Superseded by NNNN**.
- Keep each note short. Detail about the code belongs in the module's
  docstring or `THEME-CONTRACT.md`; a note says what was chosen and why.
- 0022 to 0030 were written together, from what `CLAUDE.md` used to explain.
  Its long version is in git, up to commit `bd583f7`.

| # | Decision | Date |
|---|---|---|
| 0000 | [The application ID](0000-app-id.md) | 2026-11-29 |
| 0001 | [The rendering engine: stay on WeasyPrint, reviewed yearly](0001-rendering-engine.md) | 2026-12-22 |
| 0002 | [No AI features](0002-no-ai-features.md) | 2026-08-26 |
| 0003 | [Image layout is automatic by default, overridable per picture](0003-image-layout.md) | 2026-09-02 |
| 0004 | [Stay on WeasyPrint; themes own the arrangement](0004-weasyprint-not-webkit.md) | 2026-09-01 |
| 0005 | [A picture's colour is baked into its pixels](0005-image-colour-baked.md) | 2026-09-02 |
| 0006 | [A PDF page is not a slide](0006-pdf-page-is-not-a-slide.md) | 2026-09-01 |
| 0007 | [What a build says out loud](0007-build-warnings.md) | 2026-09-01 |
| 0008 | [The window–controller seam is enforced by tests, not a type checker](0008-window-controller-seam.md) | 2026-09-01 |
| 0009 | [Flatpak file access: four folders, not home](0009-flatpak-file-access.md) | 2026-09-02 |
| 0010 | [Distribution: a tag-only Flatpak repository](0010-distribution.md) | 2026-10-07 |
| 0011 | [Timing comes from the script](0011-timing-from-the-script.md) | 2026-07-31 |
| 0012 | [Header bar: no Save or Undo buttons; no table editor](0012-not-built.md) | 2026-07-31 |
| 0013 | [The 1.x release train](0013-release-train.md) | 2026-09-23 |
| 0014 | [Protected files](0014-protected-files.md) (superseded by 0016) | 2026-07-31 |
| 0015 | [How work is done](0015-working-agreement.md) | 2026-07-31 |
| 0016 | [Golden output instead of locked files](0016-golden-output.md) | 2026-12-17 |
| 0017 | [The document is read once, by the model](0017-document-model.md) | 2026-12-21 |
| 0018 | [No maths rendering](0018-no-maths.md) | 2026-12-21 |
| 0019 | [The window is translated; the library is not](0019-translation.md) | 2026-12-22 |
| 0020 | [Static interface in Blueprint](0020-blueprint.md) | 2026-12-23 |
| 0021 | [Marks are read by the Markdown parser](0021-marks-from-the-parser.md) | 2026-12-23 |
| 0022 | [How the tests run, and where](0022-development-setup.md) | 2026-12-23 |
| 0023 | [One clock for typing](0023-one-settle-clock.md) | 2026-12-23 |
| 0024 | [A build reads the text on screen](0024-builds-read-the-text.md) | 2026-12-23 |
| 0025 | [Nothing written is lost](0025-nothing-written-is-lost.md) | 2026-12-23 |
| 0026 | [A deck is untrusted](0026-a-deck-is-untrusted.md) | 2026-12-23 |
| 0027 | [One setting, one home](0027-one-setting-one-home.md) | 2026-12-23 |
| 0028 | [The talk's two windows](0028-the-talk.md) | 2026-12-23 |
| 0029 | [A reveal step is a page](0029-a-step-is-a-page.md) | 2026-12-23 |
| 0030 | [Keys, names and the editor's look](0030-keys-and-words.md) | 2026-12-23 |
| 0031 | [The guide](0031-the-guide.md) | 2026-12-25 |
| 0032 | [A handler holds nobody](0032-handlers-hold-nobody.md) | 2026-12-27 |
| 0033 | [Slides are drawn in a process that can be ended](0033-drawing-in-a-process.md) | 2026-12-28 |
| 0034 | [The city themes](0034-city-themes.md) | 2026-12-29 |
| 0035 | [A chart is a table](0035-charts.md) | 2026-12-30 |
| 0036 | [Sections, and slides that are skipped](0036-skipping.md) | 2026-12-30 |
