# Presence — Refactor Plan

> Put this file at `docs/REFACTOR-PLAN.md` and start each Claude Code session with:
> *"Read docs/REFACTOR-PLAN.md and CLAUDE.md. Work on Phase N only. Stop at its exit criteria and report."*

Written against **v1.2.0** (commit `0bbe612`, 23 Oct 2026). About 32k lines of Python: 22 app modules, 23 `slides/` modules, about 60 test files.

---

## 0. Ground rules for every phase

1. **The scope rules in `CLAUDE.md` still apply.** No AI features. Image layout stays automatic by default, with optional per-picture `{…}` overrides handled by `image_attrs.py`.
2. **One phase per branch, one PR per phase.** Name branches `refactor/phase-N-<slug>`. Don't start phase N+1 until N is merged.
3. **No behaviour change unless the phase says so.** In the phases marked "no behaviour change", the golden tests from Phase 1 must stay byte-identical. If one changes, stop and explain why before updating it.
4. **`presence-cli` never imports GTK.** That holds in every phase. `tests/test_cli.py` must keep passing in an environment with no `gi`.
5. **Move code first, then change it.** When splitting a file, the first commit only moves code (imports updated, nothing else). Logic changes come in later commits. This keeps diffs reviewable.
6. **Run `pytest` before every commit.** Widget tests need a headless compositor (`mutter --headless` or `broadwayd`). Say so if you ran without one.
7. **Ask Rory before** dropping a dependency, deleting a user-facing feature, or changing the file format or Markdown syntax.

---

## Phase 1: Safety net (no behaviour change)

**Why:** `CLAUDE.md` relies on `chmod 444` to protect `splitter.py`, `test_slides.py`, `test_css.py` and `test_session.py`. Git doesn't store that permission: every file in the repo is mode 644, so the lock exists only on one laptop. Every later phase needs a guard that travels with the repo.

**Tasks**
- [ ] Add `tests/golden/` with 8–12 representative decks: title slide, text-only, full-bleed picture, picture beside words, two portraits, gallery, code block, `+++` reveal steps, `reveal: lists`, speaker notes, callouts, a deck using the retired alt-text tokens, and an overfull slide that triggers a continuation page.
- [ ] Add `tests/test_golden.py`. For each deck, snapshot:
  - the generated HTML (normalised: strip timestamps and temp paths),
  - the generated CSS,
  - the page→slide map from `pagination.page_the_deck`,
  - a perceptual hash, or a low-resolution PNG with a small tolerance, of each slide.
- [ ] Add a `--update-golden` pytest option. It must never be the default.
- [ ] Remove every "mode `444`" reference from `CLAUDE.md`. Replace it with: "`tests/golden/` defines current output; changing a snapshot needs an explicit reason in the PR."
- [ ] Add a CI job that runs `pytest` (headless, under `mutter --headless`) on every PR, next to the Flatpak build.

**Exit criteria:** golden tests pass on a fresh clone, CI runs them, and no file relies on file permissions any more.

---

## Phase 1b: Rename the app ID (decided)

**Decision (Rory, 29 Nov 2026):** the app ID changes from `io.gitlab.gtk4_apps1.Presence` to **`io.github.rorynuijens.Presence`**.

**Why that name:** it matches where the project lives (`github.com/rorynuijens/Presence`) and the GitHub Pages domain the Flatpak repo is published on. It's also the form Flathub requires for GitHub-hosted apps (`io.github.<user>.<App>`), so it won't need renaming again if Presence goes to Flathub. Do this now, before Phase 5a, because the GResource paths (`/io/github/rorynuijens/Presence/ui/…`) contain the ID. The README still says "do not install yet", so few installs are affected.

**Tasks**
- [ ] Add `presence.APP_ID = "io.github.rorynuijens.Presence"` (and `RESOURCE_BASE = "/io/github/rorynuijens/Presence"`) in **one** place, e.g. `src/presence/app_id.py` with no GTK import. `application.py` imports it instead of defining its own.
- [ ] `git mv` the ID-named files:
  - `io.gitlab.gtk4_apps1.Presence.desktop` → `data/io.github.rorynuijens.Presence.desktop`
  - `io.gitlab.gtk4_apps1.Presence.json` → `io.github.rorynuijens.Presence.json` (and its `"id"` field)
  - `io.gitlab.gtk4_apps1.Presence.svg` → `io.github.rorynuijens.Presence.svg` (and any symbolic icon)
  - `data/io.gitlab.gtk4_apps1.Presence.metainfo.xml` and `.mime.xml` → new names
- [ ] Update every reference: `meson.build`, `.github/workflows/flatpak.yml`, `build-aux/publish-repo.sh` (including the generated `.flatpakrepo`/`.flatpakref`), the desktop file's `Icon=`, and the tests `test_sandbox_escape.py`, `test_flatpak_permissions.py` and `test_version.py`.
- [ ] **Migrate existing users:**
  - Desktop file: `X-Flatpak-RenamedFrom=io.gitlab.gtk4_apps1.Presence.desktop;`. Flatpak then moves the old `~/.var/app/<old-id>/` data (session, recovery files, installed themes) to the new ID on update.
  - Metainfo: `<replaces><id>io.gitlab.gtk4_apps1.Presence</id></replaces>` and `<provides><id>io.gitlab.gtk4_apps1.Presence.desktop</id></provides>`, so GNOME Software treats it as the same app.
  - `publish-repo.sh` rebuilds the ostree repo from scratch on every release, so the old ref would just disappear. For the rename release and a few releases after it, also publish the old ref marked **end-of-life with a rebase to the new ID** (`flatpak build-commit-from --end-of-life-rebase=…`; check the exact syntax against the installed Flatpak's man page). Existing installs then switch over by themselves on their next update.
- [ ] Add `tests/test_app_id.py`: the old ID string appears **only** in the migration lines above (desktop `X-Flatpak-RenamedFrom`, metainfo `<replaces>`/`<provides>`, the EOL step in `publish-repo.sh`). It must appear nowhere else in the repo, and the ID-named files, manifest `"id"`, `APP_ID` and desktop/metainfo names must all agree.
- [ ] Add a metainfo `<release>` note: "Application ID changed to io.github.rorynuijens.Presence; existing installs migrate automatically."
- [ ] Record the decision in `docs/decisions/0000-app-id.md`.

**Exit criteria:** fresh Flatpak install works under the new ID. An install of v1.2.0 under the old ID, updated from a test repo, rebases to the new ID with its themes and session intact (check this by hand once and note the result in the PR). `test_app_id.py` passes.

---

## Phase 2: Domain model (no behaviour change)

**Why:** the same document gets parsed in many places. `window.py` alone imports `split_slides`, `parse_frontmatter`, `document_timing` and `starters`. Editor, slide strip, inspector, presenter and exporter each derive their own view. The fake test windows shrinking "from fourteen attributes to six" is that coupling being undone by hand.

**Target:** a pure-Python `presence.model` package (no `gi` import, enforced by a test):

```python
@dataclass(frozen=True)
class Slide:
    index: int
    source: str            # raw Markdown of this slide
    start_line: int
    title: str | None
    directives: dict       # per-slide <!-- … --> settings
    images: tuple[Image, ...]
    steps: tuple[int, ...] # reveal step start lines
    notes: str
    layout: LayoutPlan     # from slides/layout.py

@dataclass(frozen=True)
class Deck:
    text: str
    meta: dict             # frontmatter
    slides: tuple[Slide, ...]
    timing: Timing
    warnings: tuple[Warning, ...]

def parse_deck(text: str, base_dir: Path | None) -> Deck: ...
```

**Tasks**
- [x] Create `src/presence/model/` with `Deck`, `Slide`, `Image` and `parse_deck()`. Build it on top of the existing `splitter`, `frontmatter`, `reveal`, `script`, `layout` and `image_attrs` modules. Wrap them; don't rewrite them yet.
- [x] Add `tests/test_model_no_gtk.py`: import `presence.model` with `gi` blocked in `sys.modules`.
- [x] `slides/html.py` takes a `Deck` (`deck_to_html()`). `slides/css.py` does not: its inputs are the theme and page size, which the render context resolves from the deck's settings and the app's own (decision 0017).
- [x] `SettleClock` publishes a `Deck` (one immutable snapshot per settled text) instead of separate words and pictures. This keeps its current invariant (words and picture published together) but makes it a type.
- [x] Slide strip, inspector and word count read from the published `Deck`; the header chip still compares the built text with the editor's, which is the question it answers and stop calling the parsers themselves. Delete the parser imports from `window.py`.
- [x] Update the controller tests' fake windows. The fake strips take a `Deck`; the fake windows did not shrink, because none of them held parsed state.

**Exit criteria:** golden tests unchanged, `grep -n "split_slides\|parse_frontmatter" src/presence/*.py` returns only `model/` and `slides/`, and `window.py` is at least 300 lines shorter.

**Result (21 Dec 2026):** the golden tests are unchanged and the grep is clean. `window.py` is 38 lines shorter (1447 → 1409), not 300: the target was set before the window–controller decoupling, and by v1.6 the window held about 60 lines of parsing. The rest of its length is layout and action handlers, which is Phase 5. Fixes #15, #17 and #18 and the empty-line quirk went in with this phase, as the roadmap scheduled.

---

## Phase 3: Rendering engine spike (decision gate, nothing merged to main)

**Why:** every live preview runs Markdown → HTML → **PDF** → PNG through WeasyPrint and Poppler. `pagination.py` (336 lines), much of `settle_clock.py` (320) and the "CSS the engine actually understands" section of `THEME-CONTRACT.md` all exist because of that. But the app's core promise, stated in `converter.py`, is that the strip, slideshow, thumbnails and PDF are *the same picture*. A second engine puts that at risk.

**Spike:** branch `spike/webkit-preview`, time-boxed. Build three options and measure them:

| Option | Preview | Slideshow | PDF export | CLI |
|---|---|---|---|---|
| **A. Keep WeasyPrint, cache harder** | per-slide HTML hash → PNG cache, render only the changed slide | cached PNGs | WeasyPrint | WeasyPrint |
| **B. WebKit for screen, WeasyPrint for paper** | `WebKit.WebView` per slide (or one view, scrolled) | WebView, fullscreen | WeasyPrint | WeasyPrint |
| **C. WebKit everywhere in the app** | WebView | WebView | `WebKit.PrintOperation` → PDF | WeasyPrint (headless) |

**Measure for each:**
- keystroke → updated preview latency, on a 40-slide deck with images (median and p95),
- memory with 40 slides open,
- fidelity: render every golden deck both ways and diff the images. List every visible difference,
- presenter mode on a second monitor, including hotplug (the `presenter.py` notes on RHBZ #1386948 explain why the presenter moved *off* a browser view; re-check that risk),
- Flatpak size and sandbox impact.

**Deliverable:** `docs/decisions/0001-rendering-engine.md` with the numbers, the image diffs and a recommendation. **Stop here and wait for Rory's decision.**

**Result (22 Dec 2026):** spike done on `spike/webkit-preview` (scripts and raw numbers in `spike/`). The note recommends **option A**. With the stylesheet parsed once and screen-sized copies of the pictures, WeasyPrint's live render is 73 ms median and 100 ms p95, against 120 / 207 ms today, with identical output. WebKit is faster (27–45 ms), but differs visibly from the PDF in five ways, did not paint on a second output in a nested compositor, and its printed PDF is untagged and six times the size. **Rory decided on 22 Dec 2026: option A, evaluated again once a year** (next in December 2027).

---

## Phase 4: Implement the chosen engine (behaviour change: preview speed)

Phase 3 chose option A: WeasyPrint stays, for the screen as well as for paper. This phase is therefore the cache work in `docs/decisions/0001-rendering-engine.md`, not a second engine. (The outline this replaced was written for option B.)

- [x] Parse the stylesheet once: a `weasyprint.CSS` object and its `FontConfiguration`, built with the deck's `SourcePolicy.fetcher()` and held in the render context. Pass it to `render(stylesheets=…)` and leave the `<style>` out of the live page.
- [x] Screen-sized copies of large pictures, for the live path only, cached on the file's state. It changes the strip's pixels, never its layout, and needs a test of its own because the golden tests cover the build.
- [x] A per-slide HTML-hash → PNG cache, for cursor moves.
- [ ] Then see whether `LIVE_MS` can come down from 150 ms. That debounce is the larger share of what the writer waits for.

*Status:* the three caches are in. Measured on 2026-12-23 on the development
machine, on the spike's 40-slide deck at 960 px, render only: p95 went from
192 ms to 84 ms in the Light theme and from 291 ms to 58 ms in Tokyo, so the
criterion below is met. The first drawing of a slide with large photographs
still takes longer (p95 about 150 ms), because the screen-sized copies are
made then. `LIVE_MS` is unchanged at 150 ms.

**Exit criteria:** keystroke → frame p95 ≤ 100 ms on the spike's 40-slide deck (render only), golden output unchanged, and the live frame identical to today's apart from picture resolution.

---

## Phase 5a: Blueprint groundwork (no behaviour change)

**Why:** there are no `.ui` or `.blp` files. Every widget tree is built in Python (about 180 widget-building calls in `theme_editor.py`, about 110 each in `presenter.py`, `editor.py` and `theme_panel.py`). The one exception is `shortcuts.py`, which feeds an XML string to `Gtk.Builder`. Declaring static layout in Blueprint is a large part of getting the big files under 600 lines, so the build pipeline has to exist before Phase 5 starts.

**What goes in Blueprint:** static structure. That means window and dialog shells, panels, forms, header bars, menus (instead of `Gio.Menu` built in code) and the shortcuts window.
**What stays in Python:** anything dynamic or drawn. That means slide strip rows and drag-to-reorder, the table popover's drawing, the presenter's progress bar, monitor placement, and all signal handler logic. Blueprint only declares the widgets those handlers attach to.

**Tasks**
- [x] Layout: `src/presence/ui/*.blp`, compiled by meson (`gnome.compile_resources` plus a `blueprint-compiler batch-compile` custom target) into `presence.gresource`, installed under `pkgdatadir`.
- [x] Load at startup: `Gio.Resource.load(...)._register()` in `application.py`, before any template class is imported. Template classes use `@Gtk.Template(resource_path="/io/…/Presence/ui/<name>.ui")` and `Gtk.Template.Child()`.
- [x] Source checkouts: add `build-aux/dev.sh` (or document `meson setup _build && meson devenv -C _build`) so the app still runs from the repo in one command. Update "Running the app" in `CLAUDE.md`.
- [x] Flatpak: add a `blueprint-compiler` module to the manifest, **pinned to a tagged release** (it is still 0.x), built before the app module.
- [x] CI: a job that compiles every `.blp` with `blueprint-compiler` and fails on any error or warning, separate from pytest so a Blueprint mistake shows up as such.
- [x] Tests: add a `conftest.py` fixture that registers the compiled GResource (build it once per session if missing), so widget tests can build template classes.
- [x] **Pilot: `settings_dialog.py`** (363 lines, self-contained). Move its widget tree to `ui/settings-dialog.blp`; the Python keeps only bindings to `Gio.Settings`/session and handlers. Its tests must pass unchanged, or with only `Gtk.Template.Child` attribute access adjusted.
- [x] Second pilot: `shortcuts.py` → `ui/shortcuts.blp`, deleting the inline XML string.
- [x] Add a short "UI conventions" section to `CLAUDE.md`: one `.blp` per template class, file names in kebab-case matching the class, no layout properties (margins, alignment, spacing) set in Python for a templated widget, CSS classes declared in Blueprint.

**Exit criteria:** the Flatpak builds with the pinned compiler, the app runs from a source checkout using the documented command, both pilots are templated with tests green, and the CI Blueprint job is in place.

**Result (23 Dec 2026):** done, with three differences from the tasks, explained in `docs/decisions/0020-blueprint.md`. The compiled file is installed inside the package, not under `pkgdatadir`, because the Flatpak installs with pip. A template loads it on import, not `application.py`. The strict check allows the deprecation of `Gtk.ShortcutsWindow`, whose replacement looks different.

---

## Phase 5: Break up the large files (no behaviour change)

Current sizes: `editor.py` 2,496 · `theme_editor.py` 1,658 · `presenter.py` 1,567 · `window.py` 1,363 · `html.py` 909 · `document_controller.py` 892 · `css.py` 881 · `sidebar.py` 852.

**Target: no module over about 600 lines.** Each split happens in this order, so a file is only reworked once:
1. **Move commit:** split the module into the package below. Imports updated, nothing else.
2. **Blueprint commit:** the static widget tree of each new UI class moves to `ui/<name>.blp` (conventions from Phase 5a). Python keeps handlers and dynamic widgets.
3. **Tidy commit:** delete the code that is now dead.

Suggested order, biggest win first: `theme_editor.py` → `theme_panel.py` → `window.py` → `image_panel.py` / `theme_manager_ui.py` / `inspector.py` → `presenter.py` → `sidebar.py` → `editor.py`.

Suggested splits:

- `editor.py` → `editor/` package:
  - `view.py` (SourceView setup, fonts, wrap margin),
  - `find_bar.py`,
  - `formatting.py` (bold, italic, headings, line prefixes, slide/column/step inserts: pure text ops on a buffer, unit-testable),
  - `table_popover.py`,
  - `actions.py` (action group, menus, toolbar),
  - `images.py` (insert and choose image).
- `presenter.py` → `presenter/`: `slideshow_window.py`, `presenter_window.py`, `monitors.py` (placement and hotplug), `teleprompter.py`, `timer.py`.
- `theme_editor.py` → `theme_editor/`: form model (pure), widgets, preview.
- `window.py`: what's left after Phase 2 becomes layout plus wiring. Move action handlers into the controllers that own them.
- `slides/html.py`: one module per slide kind (`title`, `text`, `image`, `two_image`, `gallery`) behind a dispatch on `LayoutPlan.kind`.
**Exit criteria:** golden tests unchanged, no file over 600 lines (add a test that enforces it), every static widget tree lives in a `.blp`, and the public import paths used by tests still work, or the tests are updated in the move commit.

**Result (23 Dec 2026):** done. The golden tests are unchanged, the longest module is `document_controller.py` at 591 lines, and `tests/test_module_size.py` keeps the limit and checks meson's package list. Differences from the tasks:

- Moving, Blueprint and tidying went in as one commit per group of files, not three per file.
- `window.py` (544 lines) gave its action handlers to six new controllers, because the existing ones did not own them. The presenter and the editor split into more parts than listed; `CLAUDE.md` names them.
- `theme_loader.py`, `converter.py` and `document_controller.py` were also over the limit and are split too.
- `deck_to_html()` lost its `theme_bg` argument, which changed nothing in the page.
- One behaviour change: the theme editor's font search now filters. It raised an error on every keystroke before.
- Tests that borrowed methods from `Editor` now use the parts directly.

---

## Phase 6: Syntax cleanup (behaviour change: needs Rory's OK)

**Why:** two image syntaxes coexist. The retired alt-text tokens are still parsed by `splitter.parse_image_layout()`, and nothing reads the result. Slide, column and step separators are split with hand-written fence-aware regex.

- [x] Write `docs/SYNTAX.md`: the one authoritative spec for `---`, `|||`, `+++`, `<!-- … -->` directives, `{…}` image attributes, notes and frontmatter keys.
- [x] Move separators and attribute blocks into **markdown-it-py plugins**, so they're parsed once as tokens and never by regex over raw text. Fence handling then comes from the CommonMark parser for free.
- [x] Delete `parse_image_layout()` and the token path. Keep the golden deck with old tokens: it must still render identically to its untokened twin (that's the existing promise in `test_layout_render.py`).
- [ ] Optional: `presence-cli --migrate` rewrites old alt tokens to plain alt text.

**Exit criteria:** `SYNTAX.md` exists, there are no regex slide splitters left, and the golden tests are unchanged.

**Result (23 Dec 2026):** done; the golden tests are unchanged. `docs/decisions/0021-marks-from-the-parser.md` has the reasoning. One pattern still looks for `---` lines, as a hint of where to read next; the parser decides. `--migrate` was not built, because the old tokens do nothing.

What reads differently from 1.10.3:

- A mark, picture or setting in any kind of code is left as text: fenced, indented by four spaces, inside a list, and for pictures also between backticks.
- A mark indented by four spaces or more is no longer a mark.
- Two `---` in a row count as one. The second used to start a slide with a drawn line across the top.
- `---` on the last line no longer turns the words above it into a heading.
- `^^^` on a slide's first or last line works; it used to be shown as text.
- A `# comment` in a code block is not taken for the slide's title.
- A picture tag over two lines no longer shifts the line numbers below it.

---

## Phase 7: Packaging and project hygiene

- [x] Once the releases that carry the end-of-life rebase have shipped (Phase 1b), remove the old-ref step from `publish-repo.sh`. Keep the desktop and metainfo migration lines.
- [x] `meson.build`: replace `run_command('find', …)` with explicit source lists (or `install_subdir`), so stray files never ship.
- [x] Single version source: keep `test_version.py`, but generate the meson version from `pyproject.toml` (`run_command` reading it) so a release bumps two files, not three.
- [x] Add `ruff` and `pyright` (basic mode) to CI. Fix or suppress current findings in a separate PR first.
- [ ] The README disclaimer says "not ready for usage". Update it when 2.0 ships.

**Result (23 Dec 2026):** done, apart from the README line, which waits for 2.0. That line no longer says "not ready for usage"; it says "early software".
- The old ref is gone from `publish-repo.sh`, thirteen releases after the ID changed. Decision 0000 says what that means for an install still on the old ID.
- `meson.build` names every module, and `tests/test_meson.py` holds the list to `src/`. It reads its version through `build-aux/version.py`.
- ruff runs pyflakes, pycodestyle, bugbear and pyupgrade; import sorting was left off. pyright checks our own code, not calls into GTK, because PyGObject has no types (`typings/`).
- None of what they found was a fault a user could meet.

---

## Phase 8: Rewrite `CLAUDE.md` (last)

**Why:** it's 404 lines, and much of it is history ("used to…", "the pin is gone", "was mode 444"). That costs context every session and describes code that no longer exists.

- [x] Rewrite `CLAUDE.md` to under 150 lines, current state only:
  1. Scope rules (unchanged).
  2. Architecture map: `model/` → `render/` → UI, and which package owns what.
  3. Invariants (CLI without GTK, golden tests, one `Deck` snapshot per settle, theme contract).
  4. How to run, test and release.
  5. Code style.
- [x] Move the history into `docs/decisions/NNNN-*.md` (one short record per decision: context, decision, consequence). Useful candidates: offscreen backend removal, presenter hotplug, settle clock, buffer-not-file builds, image attribute blocks.

**Exit criteria:** `CLAUDE.md` is under 150 lines, and every statement in it is true of the current code.

**Result (23 Dec 2026):** done: from 602 lines and about 15,000 words to 140 lines and 1,100. There is no `render/` package, so the map describes `slides/`, which does that work. The reasons are in decision notes 0022 to 0030, and how a module works is in its docstring. `tests/test_docs.py` holds the length, and checks that every file, module and note `CLAUDE.md` names exists.

---

## Order and dependencies

```
1 Safety net ──► 2 Model ──► 3 Spike ──► 4 Engine ──► 5 Split files + Blueprint ──► 6 Syntax ──► 8 CLAUDE.md
      │                                                     ▲
      ├──► 1b App ID ──► 5a Blueprint groundwork ───────────┘
      └──────────► 7 Packaging (any time after 1b)
```

Phase 1b comes straight after Phase 1, because the new ID ends up in GResource paths, file names and the Flatpak repo. Phase 5a can then run in parallel with phases 2–4, since it only touches the settings dialog, the shortcuts window and the build.

Phases 1 and 2 are worth doing even if nothing else is: they make every later change cheaper. Phase 3 is the only one that can change the app's direction, which is why it ends in a written decision rather than a merge.
