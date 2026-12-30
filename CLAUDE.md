# CLAUDE.md

Presence turns a Markdown file into slides: a GTK 4 / Libadwaita editor, and
`presence-cli`, which needs no GTK. This file is the current state only.

- **Why it is so:** `docs/decisions/`, one short note per decision. Read the
  note before changing what it covers; history goes there, never here.
- **What a deck may contain:** `docs/SYNTAX.md`. **What a theme may do:**
  `THEME-CONTRACT.md`. **What is next:** `docs/ROADMAP.md`.
- **How a module works:** its own docstring.

## Scope rules

Decisions, not open questions. Do not propose work that reverses them.

1. **No AI features** (0002). No generated images, infographics or slides, and
   no stored API keys.
2. **Image layout is automatic by default, and overridable per picture**
   (0003). `slides/layout.py` places a picture from the slide's own content.
   A block after the tag overrules only what it names:
   `![a red barn](assets/barn.jpg){background opacity70}`. Alt text is a
   description, never an instruction. Only `slides/image_attrs.py` reads or
   writes the block, as a layer over `AUTO_IMAGE_LAYOUT`.

## Setup, run, test

PyGObject and GTK come from the system, everything else from pip.

```bash
# Fedora. The Debian names are in docs/decisions/0022-development-setup.md.
sudo dnf install python3-gobject python3-cairo gtk4 libadwaita gtksourceview5 \
                 poppler-glib pango blueprint-compiler glib2-devel
python3 -m venv --system-site-packages .venv
.venv/bin/pip install -c constraints.txt -e ".[dev,lint]" "weasyprint==70.0"

build-aux/dev.sh [file.md]                 # the window; compiles ui/ first
.venv/bin/presence-cli talk.md [out.pdf]   # no GTK; writes talk.pdf
.venv/bin/python -m pytest                 # always "python -m", for tests/ imports
.venv/bin/ruff check && .venv/bin/pyright
```

- **Keep WeasyPrint at 70.0**, the version the Flatpak ships and the theme
  contract was measured on.
- **Widget tests** use the `gtk` fixture and skip without a display. Run
  `mutter --headless --wayland --wayland-display=presence-test --virtual-monitor 1600x1000`
  and set `WAYLAND_DISPLAY=presence-test GDK_BACKEND=wayland`. No test calls
  `present()` on a window.
- **Golden tests** hold what Presence produces. If a snapshot has to change,
  run `tests/test_golden.py --update-golden` and give the reason in the PR.
- **After changing interface text**, run `build-aux/update-translations.sh`.
  Dutch says "je", never "u" (`po/README.md`).
- CI runs the suite, the CLI without PyGObject, the linters, the Blueprint
  compiler and the Flatpak build on every PR.

## Architecture

Everything is in `src/presence/`. The first two import no GTK, ever.

**`model/`** reads a document once. `parse_deck(text)` gives an immutable
`Deck` of `Slide`s, each knowing its place in the text and what it says. Ask a
deck; do not split or search the text again (0017).

**`slides/`** is the library behind the window and the CLI, in this order:

| Step | Modules |
|---|---|
| Read the text | `frontmatter`, `syntax` (the only reader of marks), `splitter`, `reveal`, `agenda`, `skip` |
| Decide a layout | `layout`, `image_attrs` |
| Write the page | `renderer`, `html`, `links`, `kinds/`, `chart`, `chart_html`, `stamps`, `image_effects` |
| Choose its look | `render_context` (theme, ratio, logo and stylesheet, for the window and the CLI) |
| Style it | `themes`, `theme_loader`, `theme_install`, `css`, `css_*` (text, pinned, pictures, chart), `colours` |
| Lay it out and read it back | `build`, `pagination`, `page_prints`, `lighter`, `live`, `convert` (CLI), `worker` |
| Say what went wrong | `diagnostics`, `message` |
| Hand it over | `thumbnails_render`, `theme_sample`, `handout`, `self_contained`, `script_export`, `bundle` |
| Keep it safe | `limits`, `sources` (what loads), `addresses`, `web`, `archive` (zips), `files`, `utils.open_picture` |
| Work on the text | `slide_ops`, `spellscope`, `script`, `rehearsal`, `starters`, `guide` (0031) |

**The window** is everything else. `window.py` is layout and wiring; each fact
belongs to the class that changes it:

| Owner | Of |
|---|---|
| `document_controller` | The file: path, unsaved changes, saving, `.pres` bundles; `save_as`, `outside_edits` |
| `bundle_packer`, `scratch` | Writing a `.pres` on a thread; working folders, locked in use: `finish()`, then remove |
| `build_coordinator`, `build_file` | When a build runs, its results, who waits for it; which PDF it may replace |
| `settle_clock`, `unfinished` | When typing becomes a picture, the current slide; the exports closing waits for |
| `problem_list`, `web_pictures` | The banner and its list; who lets a deck load from the web |
| `converter` | Rendering off the main thread: `convert()`, `stop()` and `render_slide_async()` |
| `open_`, `slide_`, `panel_`, `layout_`, `talk_`, `export_controller`, `built_pdf` | What the matching actions do |
| `prefs`, `session` | The app's settings; what is kept between launches |
| `editor/`, `presenter/`, `theme_editor/` | The editor, the talk's two windows, the theme editor |
| `sidebar`, `inspector`, `theme_panel`, `image_panel`, `file_dialogs` | The strip, the inspector, every file chooser |

## Invariants

- **The CLI never imports GTK**, and says the same about a deck's problems as
  the window does. A new one goes in `diagnostics.py` (0007).
- **A line number survives rendering.** Taking out a mark, a directive or an
  image block never removes its line: folds, steps and bands are line numbers.
- **A PDF page is not a slide.** Index by `slide_info["page_index"]` or
  `["step_pages"]`, never by slide number (0006). Skipped: `builds.stage_pdf` (0036).
- **One deck per pause.** `SettleClock` publishes words and picture from the
  same text, or neither; no other class times typing (0023).
- **A build reads the editor's text, never the file**, and leaves only the PDF
  behind. Saving does not build, and building does not save (0024).
- **A build only replaces a build.** Any other PDF beside the deck, an exported
  one included, is left alone. Exports go through `ExportController._export()`.
- **Nothing written is lost.** Saving may finish later, so what must follow it
  goes in `on_done`. Read a document with `files.read_text()` and write it with
  `files.write_file()`, in the form it had (0025).
- **A deck is untrusted.** Every `weasyprint.HTML()` gets a `SourcePolicy`
  fetcher, every picture goes through `open_picture()`, every zip through
  `archive.py`, every colour through `colours.safe()`. A deck asks for the web
  and a person answers; never the local network (0026). A `Worker` draws (0033).
- **A theme owns the arrangement.** Inline styles hold custom properties only;
  colour treatments are baked into the picture (0004, 0005).
- **A picture comes in one way**, `Pictures.bring_in()`, and `utils.PICTURE_TYPES`
  is the only list of types.
- **One setting, one home.** Theme, ratio and logo are the document's and
  outrank the app's, which are one object in `prefs.py` for all windows (0027).
- **Controllers reach the window through a `Host` Protocol**, declared at the
  top of their module, and never through a private name (0008).
- **Only city themes ship**: CC0, licensed fonts, no protected landmark (0034).
- **The Flatpak runs nothing on the host** and sees four folders (0009).

## Code style

- PEP 8, type hints, dataclasses, f-strings, `pathlib`, small functions, and
  docstrings on public ones. No module over 600 lines.
- Comments say what the code does and why, in plain sentences. History goes in
  the commit message or a decision note.
- A new module is listed by name in `meson.build`.
- **Interface: follow the GNOME HIG.** Sentence case. Static trees are
  Blueprint, in `ui/`, one kebab-case `.blp` per template class, listed in
  `ui/presence.gresource.xml`, `meson.build` and `po/POTFILES`. Python sets no
  margins, alignment or spacing on a templated widget (0020).
- **Set saved values first, then connect signals, in Python**, through
  `handlers.py`, which keeps no closed window alive (0032).
- **Interface text is `_("…")`** with named placeholders filled by
  `.format()`, never an f-string, or is marked `# untranslated`. Never use `_`
  as a variable in the window's code. `slides/` and `model/` write English: what
  a person reads is a `Message`, which the window puts through `said()` (0019).

## Releasing

Only when asked. The version is written in `pyproject.toml` and as the newest
`<release>` in the metainfo; add the row in `docs/ROADMAP.md`. Merge, push the
tag `vX.Y.Z`, then create the GitHub release at once, because the workflow
attaches the bundle to it (0010).
