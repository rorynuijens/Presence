# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Scope rules

Two standing constraints on what Presence is. They are decisions, not open
questions — do not propose work that reverses them.

1. **No AI features.** Presence converts Markdown to slides. It does not
   generate images, infographics, or slides from documents, and it stores no
   API keys.
2. **Image layout is automatic by default, and overridable per picture.**
   Alt text is a description, never a token string. `slides/layout.py`
   decides placement, size and fit from the slide's own content, and that is
   what a picture gets unless the writer says otherwise in an attribute
   block after the tag:

       ![a red barn](assets/barn.jpg){background contain opacity70 sepia}

   `slides/image_attrs.py` owns that vocabulary and is the only code that
   writes it. An override is a *layer over* `AUTO_IMAGE_LAYOUT`, never a
   replacement for it, so a picture that pins only its filter is still
   placed by the automatic rules — and a picture with no block resolves to
   exactly `AUTO_IMAGE_LAYOUT`, which is why decks written before any of
   this render identically.

The *retired alt-text tokens* (`![a barn|left|30](…)`) are a different syntax
from the block above, and nothing reads them as instructions. Documents
written against them keep opening, `image_attrs.description_of()` leaves the
tokens out of the alt text, and the pictures lay themselves out
automatically. `test_layout_render.py` asserts a tokened slide renders
byte-identically to an untokened one, and the golden decks
`12-retired-tokens` and `13-untokened-twin` hold the whole build to the same.

## Setting up a checkout

These steps work on a fresh clone, including a cloud environment. The plan and
the reasons behind the design are in `docs/`: `docs/ROADMAP.md` is the release
schedule, and `docs/decisions/` holds one short note per decision.

**1. System libraries.** PyGObject and the GTK stack come from the system,
not from pip.

```bash
# Fedora
sudo dnf install python3-gobject python3-cairo gtk4 libadwaita gtksourceview5 poppler-glib pango \
                 blueprint-compiler glib2-devel
# Debian / Ubuntu
sudo apt install python3-venv python3-gi python3-gi-cairo gir1.2-gtk-4.0 gir1.2-adw-1 \
                 gir1.2-gtksource-5 gir1.2-poppler-0.18 libpango-1.0-0 libpangoft2-1.0-0 \
                 blueprint-compiler libglib2.0-dev-bin
```

The CLI and the whole `slides/` library need only Pango (for WeasyPrint);
everything else is for the window. The last two compile the interface; where
they are missing, `build-aux/compile-ui.sh` uses the GNOME SDK's if that
Flatpak is installed.

**2. A virtual environment that can see the system's PyGObject.**

```bash
python3 -m venv --system-site-packages .venv
.venv/bin/pip install -c constraints.txt -e ".[dev]"
.venv/bin/pip install "weasyprint==70.0"   # the version the Flatpak ships
```

Pin WeasyPrint. pip otherwise picks the newest release, and
`THEME-CONTRACT.md` and the image-treatment code record what 70.0 does and
does not support.

**3. Golden output.** `tests/golden/` defines current output; changing a
snapshot needs an explicit reason in the PR. See "Golden output" under
Running tests.

## Running the app

```bash
build-aux/dev.sh [file.md]                # the window (needs GTK 4 and a display)
.venv/bin/presence-cli input.md           # headless CLI, no GTK — writes input.pdf
.venv/bin/presence-cli input.md out.pdf
```

`dev.sh` compiles `ui/*.blp` when it has changed, then runs `python -m
presence`, which on its own needs that done already.

The Flatpak is built by CI on every push and PR (`.github/workflows/flatpak.yml`).
Locally, with `flatpak-builder` and the GNOME 50 SDK installed:
`flatpak-builder --force-clean --user --disable-rofiles-fuse _build io.github.rorynuijens.Presence.json`.

The output argument is optional and defaults to the input with a `.pdf`
suffix. It used to be optional and *undefaulted*, so the documented command
above dereferenced `None` and died in a traceback on the first line that
touched it.

**An option given outranks the deck; one not given leaves it to the deck.**
`--theme` and `--ratio` default to `None`, and `convert()` reads `None` as
"the frontmatter's, then `light` / `16:9`". They used to default to those
values and let the frontmatter win only while they still had them, so
`--theme light` on a deck naming `dark` was silently ignored and any other
theme won. Callers that mean "as `presence-cli` with no options" pass `None`
— `tests/golden/render.py` included. `--install-theme` prints the folder the
theme went into (`Theme.source_dir`), not the source's own name.

**The version is written once, in `pyproject.toml`.** `slides/version.py`'s
`app_version()` is what the About dialog and `presence-cli --version` show; a
source checkout reads its own `pyproject.toml`, an installed copy its package
metadata. Both used to say a hard-coded `1.0.0` through two releases.
`meson.build` reads it through `build-aux/version.py`. `test_version.py` holds
the newest metainfo `<release>` to the same number and fails if a source file
writes a version of its own — so a release bumps two files: `pyproject.toml`
and the metainfo.

## Running tests

```bash
.venv/bin/python -m pytest                                   # all tests (runs tests/)
.venv/bin/python -m pytest tests/test_slides.py              # single file
.venv/bin/python -m pytest tests/test_slides.py::test_split_basic  # single test
```

Use `python -m pytest`, not the bare `pytest` script. Several test files
import helpers with `from tests.… import`, which needs the repo root on
`sys.path`, and only `python -m` puts it there.

**Without a display** the suite still runs: every widget test skips through
the `gtk` fixture (about 245 of them) and the rest pass. To run the widget
tests too, start a headless compositor and point the tests at it:

```bash
mutter --headless --wayland --wayland-display=presence-test --virtual-monitor 1600x1000 &
WAYLAND_DISPLAY=presence-test GDK_BACKEND=wayland .venv/bin/python -m pytest
# or: gtk4-broadwayd :5 &   then   GDK_BACKEND=broadway BROADWAY_DISPLAY=:5 .venv/bin/python -m pytest
```

**In a container** — CI, or a cloud session — two things differ from a
desktop. GdkPixbuf decodes PNGs through glycin, which runs each loader in a
bubblewrap sandbox; bubblewrap cannot create namespaces in an unprivileged
container, so every texture made from a PNG comes back empty and the
presenter tests fail. Run the container privileged, as CI does. And as root a
read-only folder is still writable, so the one test that needs one skips.

**Widget tests work.** They did not for a long time, because `conftest.py`
pinned `GDK_BACKEND=offscreen` — a backend GTK 4 removed. `Gtk.init_check()`
still returned True and the first widget constructed then segfaulted, which
read as a GTK 4 limitation and was in fact the pin's doing. The pin is gone.

Anything that builds a widget takes the `gtk` fixture, which skips when there
is no display rather than failing inside a constructor; without one, run a
headless compositor (`broadwayd`, `mutter --headless`) and point
`WAYLAND_DISPLAY` or `DISPLAY` at it. What the pin was there for — a test run
must never throw a window onto the desktop — holds because **nothing presents
a window**: a GTK widget, toplevels included, is neither mapped nor visible
until something calls `present()`. A class that presents one of its own from
`__init__` is tested with that collaborator replaced, which is how
`test_presenter.py` builds `PresenterWindow` without fullscreening a slideshow
onto the developer's screen.

Two more fixtures come from `conftest.py`. `app_factory` builds registered
`Application` instances — an app reports its actions and accelerators only
once registered, and registering exports an object on the session bus, so each
gets a unique id and `NON_UNIQUE`. On the way out it stops every window's
settle clock before destroying it: `destroy()` does not run a window's
shutdown, and a window a test left open (the quit tests leave unsaved ones on
purpose) went on firing live renders inside whichever later test spun the
main loop, which failed `test_settle_clock.py` about one run in three.
`isolated_session` is **autouse**: it
redirects `session._config_dir` and `_data_dir` to a temp directory, because
building a `MainWindow` writes the user's session file (`__init__` sets the
theme-panel button active, whose toggle handler saves the window state), and a
Presence the user had open would have its state clobbered.

The older controller tests still drive the real class against a stand-in
window (`test_build_status.py` established that pattern, and
`test_document_controller.py`, `test_export_controller.py` and
`test_build_coordinator.py` follow it). That is still the right shape for
logic that only needs the window's few attributes — it is faster and needs no
display — but it is no longer the only option. Those stand-ins are also the
coupling made visible: each one is a re-declaration of what its controller
asks the window for, so a stand-in that has to grow a field is a controller
that has grown a reach. They shrank when the state moved to its owner —
`FakeWindow` in `test_build_coordinator.py` went from fourteen attributes to
six, and what it dropped is now set on the coordinator itself.

**Golden output.** `tests/golden/` defines current output; changing a
snapshot needs an explicit reason in the PR. `tests/golden/decks/` holds
seventeen decks that between them use every layout and every piece of slide
syntax, and `test_golden.py` builds each one the way `presence-cli` does and
compares four things against `tests/golden/expected/`: the HTML and the
stylesheet, exactly; the page every slide and reveal step landed on, the
folds, the overflowed slides and the warnings, exactly; and every page of the
PDF as a 320-pixel picture, within a tolerance, because a different Cairo or
FreeType can move a pixel without anything a reader would see changing.

The build runs in a subprocess (`tests/golden/render.py`) that points
fontconfig at the Liberation fonts in `tests/golden/fonts/` and nothing else,
and the theme folders at an empty directory, so the snapshots are the same on
any machine whatever it has installed. Paths are written as `<DECK>` and
`<SRC>`, and a picture baked into a data URI is named after its pixels, not
its PNG bytes. When a change means to alter the output:

```bash
.venv/bin/python -m pytest tests/test_golden.py --update-golden
```

and say in the PR which snapshots moved and why. The option is never the
default. A deck added to `decks/` fails `test_every_deck_has_a_snapshot` until
it has one.

**CI runs it.** `.github/workflows/tests.yml` runs the whole suite in a Fedora
45 container under `mutter --headless` on every push and PR, beside the
Flatpak build, and runs the CLI and golden tests again in a Python with no
PyGObject at all. `presence-cli` must never import GTK, and until that job
existed it did: `presence/__init__.py` imported the window, and
`theme_loader.py` imported GLib to find the user's data folder. The package
now loads `Application` only when asked, and the theme loader follows
`$XDG_DATA_HOME` by hand where GLib is not installed.

**Lint.** CI also runs ruff and pyright, both configured in `pyproject.toml`
and pinned in its `lint` extra:

```bash
.venv/bin/pip install -c constraints.txt -e ".[lint]"
.venv/bin/ruff check
.venv/bin/pyright
```

PyGObject ships no types, so `typings/` tells pyright that whatever is
imported from `gi` exists, and nothing from GTK is checked. The checks for
`None` are on in `slides/` and `model/` only.

## Code Style
- Follow PEP 8 style guidelines
- Use type hints for function parameters and return types
- Use dataclasses for data models
- Prefer f-strings for string formatting
- Use pathlib for file paths

## Conventions
- Use snake_case for variables and functions
- Use PascalCase for classes
- Use UPPER_CASE for constants
- Keep functions small and focused
- Write docstrings for public functions
- Strict adherence to GNOME HIG for UI/UX decisions

### UI conventions

Static widget trees are written in Blueprint, in `src/presence/ui/`; Python
keeps handlers, saved values, and anything dynamic or drawn (decision 0020).
Every static tree is there; what stays in Python is a list's rows, a drawn
area, and the text view itself, whose class depends on what is installed.

- One `.blp` per template class, named after it in kebab-case:
  `PresenceSettingsDialog` is `settings-dialog.blp`. A new file is also
  listed in `ui/presence.gresource.xml`, `meson.build` and `po/POTFILES`.
- The class is decorated with
  `@Gtk.Template(resource_path=ui_path("settings-dialog"))`. `ui_path()`
  (`resources.py`) loads the compiled `presence.gresource`, which is
  generated and never committed.
- No margins, alignment, spacing or other layout set in Python for a
  templated widget, and its CSS classes are declared in Blueprint.
- **Set saved values first and connect signals second, in Python.** A signal
  declared in the `.blp` is live while the values go in, and its handler
  would save every setting just because the dialog opened.
- A template that holds one of our own widgets needs that class imported
  first. Constructor arguments are lost on a widget a template builds, so give
  it its properties in the `.blp` and its collaborators through a method
  (`FindBar.attach(view)`).
- Every string a person reads is `_("…")`, or carries `// untranslated`.
- `build-aux/compile-ui.sh --strict` is what CI runs: it fails on a warning
  or on formatting.

## Architecture

**No module is over 600 lines.** `test_module_size.py` holds that. **A new
module is also listed in `meson.build`**, by name, under its package: a pip
install finds it by itself and meson does not (`test_meson.py`). A file that outgrows it is split by what its
parts are about.

The codebase lives entirely under `src/presence/` and splits into two layers:

**`src/presence/slides/`** — pure library, no GTK dependency. Pipeline:

1. `frontmatter.py` — strips and parses YAML frontmatter from the top of the document.
2. `syntax.py` / `splitter.py` — **the marks, read by a Markdown parser** (decision 0021; `docs/SYNTAX.md` is the spec). `syntax.py` holds `---`, `|||`, `^^^`, `+++`, `<!-- agenda -->`, pictures and `<!-- key: value -->` as markdown-it-py rules in a parser that only looks: `read()` gives the marks, code blocks, outermost list items and headings by line, `pictures()` and `directives()` give character offsets, `dividers()` finds the slides. Nothing else decides what is code. The text is still cut by line and offset (`syntax.cut()` keeps line breaks), because a fold and a step are line numbers. **It is fast because it reads one slide at a time and remembers**: a whole-deck parse is about 17 ms, a keystroke about 0.9. `splitter.py` does the cutting, plus title-slide detection and titles. `test_syntax.py` holds ordinary decks to the splits the old patterns made.
3. `reveal.py` — reads a slide's *steps* off it: the ``+++`` markers, or every top-level list item under `reveal: lists`. Returns the Markdown to render — markers blanked, never deleted, so every line number after one is still the line the fold names — together with the line each step begins at. It also marks a rendered fragment (`mark_hidden`, `expand`), which it can do without knowing any HTML because it works off the `data-src-line` stamps the renderer already writes.
4. `renderer.py` — converts Markdown fragments to HTML using `markdown-it-py` with optional Pygments syntax highlighting. **The two post-render passes match a block's attributes rather than assuming it has none.** They did not, and every build stamps `data-src-line` on every block — so `<pre><code data-src-line="7" class="language-python">` matched neither the highlighter's pattern nor the callout's, and a real build shipped unhighlighted code and a blockquote reading `[!tip]` out loud. Only the preview, which passes no line offsets, ever saw either feature work. Both now carry the stamp onto the element they produce, because that is what a fold names and what a reveal step hides.
5. `css.py` — builds the full CSS string from a `Theme` object via `build_css(theme, width, height, logo_b64)`: the slide and its words from `css_text.py`, the picture arrangements from `css_pictures.py`, then the variants, the footer and the theme's own stylesheet. Colour values from theme files go through `colours.safe()` before they are interpolated, to prevent CSS injection.
5a. `colours.py` — **what a colour is, decided once (#21).** The allowlist is exactly what `parse()` can read: `#rgb`, `#rgba`, `#rrggbb`, `#rrggbbaa`, `rgb()`/`rgba()` with 0–255 channels, the 148 CSS colour names, `transparent`. `safe()` guards every colour written into a stylesheet — the slide CSS, the slide background, the HTML thumbnail page, and the GTK CSS of the theme swatches, which had no check at all; `contrast_ratio()` grades any of them; `from_floats()` rounds a picker's channels rather than truncating them; `with_alpha()` makes any of them see-through, for the progress bar's track and the thumbnail page's borders, which used to append two hex digits to whatever the accent was and so vanished for `teal` or `#abc` (#22); a picture's tint is baked from `parse()` too. Three copies used to disagree: both guards accepted `#abcde` and any word, one allowed surrounding spaces and the other did not, and the contrast check read only hex, so the manage list silently skipped its warning for a theme written with colour names.
6. `layout.py` — decides how a slide is laid out: `choose_layout(cleaned_md, images, aspects, side_ordinal)` returns one of `text`, `bleed`, `single`, `pair`, `gallery`. It picks a width from how much text shares the slide (`auto_size`: half and half until the words stop fitting in half a slide), whether each gallery cell crops or letterboxes (`cell_fit`), and whether two portraits should flank it. **A lone picture goes beside the words, never behind them** — only a slide with no text at all gets a full-bleed image, because there is nothing to set it beside. A picture is shown as it is: the gradient that used to wash the theme's background across its edge, and the 75% opacity that faded the whole thing, both existed to keep a caption legible on a photograph and went when the caption did. `AUTO_IMAGE_LAYOUT` has no `gradient` or `fade` key, `css.py` no rule to honour one, and `opacity` is 100 — which is what the gallery always rendered at, since it never read the value. Which side it takes alternates down the deck (`single_side`), and that is the one thing here that is not a function of the slide's own content: `side_ordinal` counts the lone pictures before it, so `html.py` must count them over *every* slide, before its `only_index` skip, or a single-slide render and the build would put the same picture on opposite sides. Shapes come from `utils.image_aspect()`, which reads the header via Pillow cached on mtime, so the live render can afford it. `AUTO_IMAGE_LAYOUT` is the single owner of what an automatically placed image looks like — no other module may read a treatment value off a parsed image. **Every plan also carries what it was decided from** — `text` (`none`/`short`/`long`, from `text_weight()` over the same 40-word threshold `auto_size()` uses), `images`, and `shapes` (`shape_of()` per picture) — because a stylesheet can neither count words nor read an image header, and without them a theme could not arrive at an arrangement of its own. Those are facts, not decisions: nothing here branches on `shapes` except the portrait test that earns the pair.
7. `html.py` — `deck_to_html(deck, css, logo_b64, …)` assembles the complete HTML document from a `Deck` (see `presence.model` below); each slide becomes a `SlideContent` and `kinds.render_slide()` hands it to the module for its plan's kind (`slides/kinds/`: `title`, `text`, `image`, `two_image`, `gallery`; what they share is in `content.py`). Gallery rows carry an inline pixel height: indefinite rows collapse images set to `height:100%`, which renders the whole grid empty. Every slide div is stamped with `data-slide-index` by `stamps.stamp_index()` after dispatch, not in the five kinds, so a new layout cannot be added without it — and with `data-layout`, `data-text`, `data-images` and `data-shapes` by `stamp_layout()` beside it, for the same reason. `choose_layout()` is therefore called for *every* slide, including a cover and a slide of pure text, since the plan is what gets published as much as what gets dispatched on. With `reveal=True` a slide holding steps is written out once per step, stamped `data-step` / `data-steps` by `stamp_step()` beside the others.

**A measurement is a custom property; an arrangement is a rule.** Panel geometry, the gallery's tracks, a cell's `object-fit` and the progress bar's width used to be written onto the element as inline styles, which outrank every selector — so the arrangement was not a theme's to change, whatever the stylesheet said. `kinds/image.py::_geometry()` returns only `--p-img-size` and `--p-img-pad`, and `css_pictures.py` holds the rules that read them, keyed on `data-img-pos` and `data-split`. The remaining inline styles in a rendered deck are custom properties and nothing else; `test_layout_attrs.py` fails if a raw `width`, `padding`, `object-fit`, `opacity` or grid track goes back inline. The one value a theme must leave definite is `grid-auto-rows`: an image at `height:100%` in an indefinite row collapses and empties the grid.
8. `themes.py` / `theme_loader.py` / `theme_install.py` — `Theme` dataclass, discovery of theme directories, and putting themes in the user's folder (install, save from the editor, uninstall). A loaded theme remembers its folder (`source_dir`, `""` for a built-in). **Saving an edited theme starts from a copy of that folder** (`stage_theme()` / `save_theme()`, #19), so its pictures, licence, unknown `theme.json` keys and fonts survive, and an edit goes back into the theme's own folder even when its identifier changed; a new theme, a copy, a built-in or a deck's carried theme gets a folder of its own. The editor lists a theme's fonts from that folder (`theme_fonts()`), not from beside a `theme.css` it may not have. **Caches are keyed on what the files hold** (#20): `load_all_themes()` on every theme folder's name and the state of its `theme.json`, `theme.css` and `fonts/` — not the themes folder's own mtime, which an edit inside a theme folder does not change — and the converter's render context on `theme_fingerprint()` and the logo's and deck stylesheet's state. The chooser's preview pictures are named after a digest of the stylesheet and ratio they were drawn with (`ThumbCache.file_name()`), so any edit is a new picture.
9. `pagination.py` — what can be read back off a page WeasyPrint has already laid out: which page each slide starts on and which page each of its reveal steps is on, which slides were fragmented, where each slide's fold falls, and the PDF built from those pages alone. `page_the_deck()` does all of it in the one order that gets right answers, so both engines take the same steps rather than each keeping its own copy of them. Pure WeasyPrint, no GTK, because both engines need it.
10. `diagnostics.py` — the sentences a finished build has to say. Overflowing slides, pictures that did not resolve, pictures the deck may not load, a theme that is not installed: each produces a slide that looks deliberate, so none can be left to the rendering to convey. One function over one set of facts, so the CLI's stderr and the window's banner agree about the same deck.
    It also words a build that **did not finish**: `describe_failure(exc)` turns the exception itself into one sentence — the file and the OS's reason for an `OSError`, the library's own message for its `ValueError`/`ImportError`, and the error's name and first line for anything else. The window used to replace every unrecognised failure with "check your Markdown for errors", which was almost never the cause: the renderer accepts any text. The converter words it on the worker thread, before the exception is flattened to a string, and the CLI uses the same function.
11. `thumbnails.py` / `thumbnails_render.py` — PDF-to-picture rendering, by Poppler and Cairo. `render_thumbnails()` (strip), `render_slides_hires()` (image and handout export) and `render_page_png()` (one page, for the strip's live row and the slideshow) all take an optional `pages` list saying which PDF page each slide starts on.
12. `sources.py` — **what a deck may load.** `SourcePolicy.check()` says whether a picture's address may be read: a saved deck reads its own folder and the installed theme folders; an unsaved draft (no folder) may read local files anywhere, because the writer put every picture there; the web only when the frontmatter says `remote_images: true`; `data:` always. `html._screen_images()` blanks every picture the policy refuses before Pillow, the size check or WeasyPrint can touch it, and records it in `slide_info` as `outside_images` or `remote_images` for the banner. `SourcePolicy.fetcher()` is handed to **every** `weasyprint.HTML(...)` call — the build, the live render, the CLI, the handout (`data_only()`) and the theme thumbnails — so a theme's `url()` or an SVG cannot fetch past the check. When a draft is saved for the first time, `Editor.adopt_outside_pictures()` copies its outside pictures into `assets/` so they still load.

    **A policy lives for one render, and remembers what it saw.** `check()` resolves a picture's folder once per policy (`_real_dirs`) and `lstat()`s the picture itself once, remembering whether it is a file (`is_file()`, which `_screen_images()` asks instead of stat-ing again); only a picture that is itself a link is resolved in full. Resolving folder by folder used to cost about nine `lstat()` calls a picture, for every picture on every slide, on every live render. Nothing is kept from one render to the next — the converter makes a new policy each time — so a file that moves between renders is seen to move. `test_render_fixed_costs.py` counts the calls and holds the shortcut equal to `Path.resolve()`, links and `..` included.

    **Where a picture may come from is one question; what it may be is another.** Pillow picks a reader from a file's first bytes, not its name, and its EPS reader hands the file to Ghostscript, which runs it as a program. So a deck from someone else could carry an EPS named `photo.png` (GHSA-r543-q48m-4c9j). Presence's own reads — the shape check (`utils._size_for()`) and the colour treatments (`image_effects._baked()`) — go through `utils.open_picture()`, which opens only `PICTURE_FORMATS` (PNG, JPEG, GIF, WebP, BMP, TIFF; SVG never reaches Pillow). WeasyPrint's own loading refuses EPS from 70.0, by switching Pillow's Ghostscript off for the whole process on import; the allowlist does not lean on that, because it would then depend on import order. The shipped Flatpak was never exposed, since the GNOME runtime has no `gs`; a pip install on a machine with Ghostscript was. `test_picture_formats.py` holds both layers, each against a stand-in `gs`.
13. `handout.py` — the talk as a document: each slide's picture with the `^^^` script beneath it, images inlined as data URIs. Deliberately unthemed — a theme is display type for a room, a handout is read at arm's length.
14. `archive.py` — **unpacking a zip someone else made.** `check_archive()` refuses a zip whose entries would unpack past a byte limit or number past an entry limit (`PRES_MAX_*` for bundles, `THEME_MAX_*` for themes), or whose names climb out of the destination; the stated sizes are a safe ceiling because Python's zipfile stops reading an entry at its stated size. zipfile never creates symlinks, so there is no symlink check. Both `.pres` opening and theme install go through it.
15. `bundle.py` — what goes into a `.pres` and what comes out. `pack()` writes **every** file in the working folder (symlinks left out); it used to write `slides.md`, the PDF and only the top level of `assets/`, so a root `logo.png` or `assets/photos/` vanished on the first save. `copy_deck_files()` is what Save as uses in either direction — `assets/`, `theme/`, and each file `referenced_files()` finds (relative picture sources, `logo`, `custom_css`). `carry_theme()` keeps a copy of the deck's theme in `theme/` on every save, but only for a deck that names one in its frontmatter and only when that theme is installed here (a built-in needs no copy; an uninstalled one keeps the copy it came with).
16. `starters.py` — the decks File › New window starts from (Blank, Talk, Lecture, Workshop). Pure strings, so the CLI and tests can build them; `test_starters.py` fails if one produces a Presence warning, or if together they stop showing `---`, `|||`, `^^^`, `+++` and `reveal: lists`. Ctrl+N opens `DEFAULT` (Talk) without asking; the menu's submenu goes through `win.new-from::<key>`.
17. `rehearsal.py` — what a rehearsal keeps: each slide's measured time, filed under `slide_key()` (its text and script, whitespace collapsed) rather than its position, so a moved or newly inserted slide does not hand its time to a neighbour. An edited slide is found again by its title when that title names exactly one slide both then and now. `Rehearsal.merged()` keeps the old time of a slide skipped this run and drops slides no longer in the deck. The GTK side's owner is `presence/rehearsals.py` (`DeckRehearsals`, one per window), which files a document's rehearsal under `session.rehearsal_path_for()` — in the app's data folder, never beside the deck — and holds an unsaved draft's in memory until its first save gives it a name.
18. `slide_ops.py` — **moving, duplicating, deleting, dragging and adding a slide as one edit to the text.** A slide is a span (`slide_spans()`, the model's `Deck.spans`), and every operation answers with a `SlideEdit`: one range and what replaces it, plus where the cursor goes. The text between two spans — blank lines and the `---` — stays where it is while the spans trade places, so the writer's separators are never rewritten and Undo takes back exactly the one change. `move_slide_to()` (the strip's drag) and `insert_slide()` (its add button) follow the same rule. Both used to split the deck and join it back with a fixed separator, rewriting every gap in the document to move or add one slide (#18). The strip's row menu (Move up, Move down, Duplicate, Delete) emits `slide-move` / `slide-duplicate` / `slide-delete`, the editor's Alt+Up / Alt+Down emit `move-slide`, and `SlideController` applies all of them. GtkSourceView binds Alt+Up/Down to `move-lines` on its own class, so the editor catches them in a capture-phase controller. `test_slide_ops.py` and `test_slide_move_ui.py` pin it.
19. `spellscope.py` — **which parts of a deck are not prose**: `unchecked_ranges()` gives the frontmatter, code, a picture's source and `{…}` block, link targets, bare URLs and HTML comments as character offsets, and `language_of()` reads the frontmatter's `lang`. A picture's description is checked on purpose — it is the PDF's alt text. Pure strings, so the rules are tested without GTK (`test_spellscope.py`).
20. `agenda.py` — the agenda slide's text rules; see "The agenda" under Slide syntax.
21. `self_contained.py` — **an exported HTML page carries what it shows.** `self_contained(page, policy, base_url)` puts every `<img src>`, and every `url()` in a `<style>` block or a `style` attribute, into the page as a `data:` URI, read through the deck's `SourcePolicy.fetcher()` so the export cannot carry a file the slides were not allowed to show. Slide text that merely mentions `url(…)` is left alone, because only those three places are looked at. A refused or unreadable address stays an address and is reported, and Export HTML says how many (#24). `Converter.self_contained_html()` builds the same policy the build used; Export HTML writes the result on a thread. It used to copy the build's page, whose pictures are paths and whose theme fonts are `file://` addresses into this machine's theme folder.
22. `script_export.py` — **the script on its own.** `script_of(deck, MARKDOWN | PLAIN)` writes the deck's title, then each slide's label (`slide_label()`, the handout's "Slide 3 · Results") with its `^^^` notes under it; every slide is listed, notes or not. Markdown keeps the notes as written; plain text reads them through `script.parse_script()`, the presenter's own reading, so the marks come off and a list keeps its bullets and numbers. HTML comments are left out of both. Not in `script.py` because the model imports that module and this one takes a `Deck`. Export › Script… asks the form first (an `Adw.AlertDialog`, as Export PDF asks about steps), because a file chooser cannot say which file type was picked, and reads the editor's text, not a build.

**`src/presence/model/`** — **the document, read once.** `parse_deck(text)` gives an immutable `Deck`: `meta` (the frontmatter), `slides`, `separator_lines` (every line that divides, the settings fences included) and `settings_lines`. Each `Slide` knows where it is (`start`/`end`, beginning at its first line so an indent on that line moves with it; `start_line`; `opening_line`, the divider above it) and what it says (`body`, `notes`, `images`, `directives`, `cleaned`, `steps`, `title`, `section`, `has_agenda`, `step_marker_lines`, `key`, `timing(wpm)`); the deck lists its `sections` for an agenda. The build, the live render, the strip, the inspector, the word count, the exporter, the rehearsal keys, `slide_ops` and the editor's bands all read it, and `utils.compute_slide_start_lines()` delegates to it (decision 0017). No GTK; `test_model_no_gtk.py` imports it with `gi` blocked.

**A slide's place comes from the split, never from a search (#15).** The offsets used to be found by searching for each slide's text, so a deck whose title repeats its first slide's heading put slide 1 inside the settings block, and every fold and band on it on the wrong line. Each slide now keeps the position its split part had, and the body starts at `len(text) - len(body)`.

**Cheap enough for every keystroke.** The editor reads the deck on every edit. The spans are worked out up front; everything a slide *says* is read lazily and remembered by its text (`_notes_split`, `_title_of`, `_step_lines_in`, `lru_cache`), so the 299 slides that did not change cost a lookup. `test_syntax.py` pins that a keystroke parses one slide. `frontmatter._read_yaml()` is cached for the same reason and hands back a copy.

**What the model does not hold.** No layout plan: that depends on the source policy and the pictures the build screened. No warnings: those come from the build's `slide_info`. `css.build_css()` does not take a `Deck`, because the stylesheet depends on a theme and page size the render context resolves from the deck's settings *and* the app's.

**Frontmatter is a mapping or it is not frontmatter.** `frontmatter._load_block()` is the one test, and `parse_frontmatter()`, `frontmatter_span()` and so `set_frontmatter_value()` all go through it: a `---` block that YAML reads as a string, list, number, nothing but a comment, or cannot parse, stays in the deck as written. `---\n# Slide one\n---` used to parse as an empty settings block and swallow the slide; `---\ntheme\n---` crashed the build in `_normalise()`.

**`src/presence/`** (GTK 4 / Libadwaita frontend):

- `application.py` / `window.py` — app lifecycle and main window. The window is layout and wiring: its tree is `ui/main-window.blp`, its keys `accelerators.py`, and what an action does belongs to a controller, each with its own Host protocol: `slide_controller.py` (`win.slides`: move, add, duplicate, delete), `panel_controller.py` (`win.panels`: between the inspector and the document), `talk_controller.py` (`win.talks`: present and rehearse), `built_pdf.py` (`win.pdf`), `open_controller.py` (`win.opening`: starters, the chooser, recent files, an abandoned draft) and `layout_controller.py` (`win.layout`: the strip, the inspector, the window's size, and remembering them).
- `app_id.py` — **the application ID, written once**: `io.github.rorynuijens.Presence`, and `RESOURCE_BASE` for GResource paths. No GTK import. The files that cannot import it — manifest, desktop file, metainfo, `meson.build`, `publish-repo.sh` — are held to it by `test_app_id.py`, which also fails if the ID used until 1.4.0 appears anywhere but the migration lines in the desktop file and the metainfo (decision 0000).
- `editor/` — GtkSourceView-based Markdown editor. `view.py` is the widget, what the app asks of it, and the order one change runs in: `changed` first, then the tags, then the slide bands and wash. The rest works on a plain buffer or on strings, so it is tested without a widget: `buffer_text.py` (the text and its `Deck`, read once per edit, and which lines the edit touched), `markup_tags.py`, `slide_blocks.py` (bands, wash, focus mode), `line_overlays.py` (drawing them, and the folds), `actions.py` over `formatting.py`, `find_bar.py`, `table_popover.py`, `image_files.py` (copying next to the deck), `pictures.py` (chooser, drop, paste), `picture_cursor.py`, `spelling.py`, `colours.py`, `source_view.py`. The toolbar carries slide-structure inserts only; formatting lives in its overflow menu and the text context menu, both driven by the `editor.*` action group. The image button opens a file chooser directly — there is nothing to configure on the way in. Alt text highlights as one description. Both the chooser and drag-and-drop go through `DeckFolder.copy_in()` (`image_files.py`), which copies the picture next to the document under a name a picture tag can carry: `syntax.py` ends an image source at whitespace or a closing paren, so `asset_name()` turns "My Holiday Photo.png" into `My-Holiday-Photo.png` and "shot(1).png" into `shot-1.png`. Without it those tags parse as no image, or as a truncated path. A different picture of the same name gets a numeric suffix rather than replacing what an existing tag points at.

  **Pasting a picture.** `paste-clipboard` (Ctrl+V and the context menu's Paste alike) is intercepted only when the clipboard offers a texture and no text — an office app that offers both most likely meant the text. `paste_picture()` names it `pasted-<date>-<time>.png` and sends it through `DeckFolder.copy_in()`, so it follows the drag-and-drop naming; an unsaved draft holds it in `session.pasted_dir()` and the first save's `adopt_outside_pictures()` brings it in. The tag goes in as `![](…)` with the cursor inside the brackets: alt text is a description, and Presence cannot write one. `prune_recovery_files()` sweeps `pasted_dir()` with the drafts that point at it.

  **The editor follows the system style.** Two colour schemes ship — `presence-markdown-light.xml` and `presence-markdown-dark.xml` — and `colours.apply_scheme()` picks between them off `Adw.StyleManager.get_dark()`, re-picking on every `notify::dark`. There used to be one, `presence-markdown.xml`, pinned to a white background, so a writer in GNOME's dark style got dark chrome around a white sheet with no preference anywhere to change it. It was left as it was and still installed, sitting behind the new pair in the fallback chain (which ends at GtkSourceView's own `Adwaita`/`Adwaita-dark`). Neither new scheme defines `selection` or `cursor`: leaving them out is how the user's accent reaches the editor, where the old scheme pinned GTK 3's `#4a90d9`. The tags the *buffer* colours rather than the scheme — separators, the three image-tag layers, focus mode's wash — are re-set from `TAG_COLOURS` on every re-pick, because a scheme cannot reach a `GtkTextTag`. `Editor` holds a handler on the style manager, which outlives every window, and drops it on `notify::root` so a closed window's editor is not kept alive by it. `test_editor_style.py` pins all of this. Registration matters too: `_register_style_schemes()` appends the package directory to the manager's search path, because meson installs the schemes somewhere already searched and a pip install does not — there the editor silently fell back to plain Adwaita.

  **A keystroke pays for its own lines (#16).** `insert-text` and `delete-range` record which lines an edit touched (`BufferText`), and only those are re-tagged; the text is read once per edit and shared. The whole buffer is re-tagged when typing pauses — `SettleClock` calls `Editor.rescan()` when it publishes — which is also what catches a picture tag whose description runs over several lines. `test_editor_retag.py` holds the incremental tags equal to the old full pass over random edits.

  **Spelling.** libspelling, optional like PangoCairo: without it the editor simply does not underline. `SpellCheck.rescan()` runs at the settle point, sets the checker's language from `language_of()` and lays the `gtksourceview:context-classes:no-spell-check` tag over `spellscope.unchecked_ranges()` — only when the ranges moved, so a pause in a long deck costs no buffer-wide re-tag. **The GNOME 50 runtime ships enchant and hunspell but not libspelling**, so the Flatpak builds it (the `libspelling` module in the manifest); without that module the shipped app would silently have no spell checking. Dictionaries are the runtime's, which installs only the languages Flatpak is configured for; a `lang` with no dictionary underlines nothing. `test_editor_spelling.py` drives the real checker.
- `converter.py` — `Converter(GObject.Object)`, the render pipeline. One engine, two speeds. `render_slide_async()` is the live path: one slide → HTML → WeasyPrint → PDF → PNG plus its fold line, on a worker thread. It draws through `slides/live.py`, which keeps the parsed stylesheet, screen-sized copies of large slide pictures and finished frames (the stylesheet and a frame are reused only while every file they read, fonts included, is unchanged); `test_live_cache.py` holds its picture equal to an uncached render. The build keeps none of this. `convert()` is the whole deck → HTML → PDF → thumbnails, emitting `conversion-started / conversion-complete / conversion-failed`. **Both take the document as text** — `convert(text, base_dir, output_path)`. It used to take a path and read it, which forced every build to put the buffer on disk first. `build_preview()` and the converter's own watch mode were removed in 1.4.0; nothing called either. Both share the cached theme/CSS resolution in `render_context.py`. **A finished build gives its memory back**: `_build()` calls `memory.release_unused()` (a cycle collection, then glibc's `malloc_trim`) after `_run()` returns, not inside it, because `_run()`'s locals hold the laid-out document. The one-page-per-slide export lays the deck out again on a thread of its own and releases the same way, once its own work function has returned. Without it forty rebuilds of one small deck reached about 530 MB, with it about 295. `test_build_memory.py` pins the order.
- `sidebar.py` — thumbnail strip. Two sources feed it and they are kept apart on purpose: everything the document alone can answer — title, number, script indicator, per-slide timing — is read off the published `Deck` by `slide_facts()` (`strip_facts.py`) on every pause in typing, so it is never a build behind; only the picture and the overflow badge need a build. Pictures are matched to slides by content, never by index (`carry_over()`), and a row whose own slide has changed since the build is marked out of date rather than showing a stale picture silently. A row takes a drop only from a drag that began in its own strip (`Sidebar._dragging_from`, set on drag-begin and cleared on drag-end): the drop target accepts any integer, so a row from another window's strip moved a slide here by that deck's numbering (#24b). How big it draws them is the writer's, set by a slider in the strip's own toolbar between `THUMBNAIL_MIN` and `THUMBNAIL_MAX` and persisted as `thumbnail_size` in the window state.
- `presenter/` — presenter view (current slide + notes + timer). `SlideshowWindow` — the audience screen — shows pages of the built PDF as textures, pre-rendered on a thread when it opens. Navigation is a texture swap and blanking is `set_blank()`; there is no browser and no JavaScript anywhere in the app's own output.

  **The presenter is a window, not a canvas.** Its controls are an `Adw.HeaderBar` in an `Adw.ToolbarView`, with the slide-progress dots as a second top bar beneath it. They were a plain `Gtk.Box`, and the window had no header bar at all: no title, no close button, nothing to drag, and no way out but the End button or Escape. End is a plain button — `destructive-action` warns that something will be lost, and ending a talk loses nothing. The progress dots span the full strip now rather than sitting at a fixed pitch, so how far along the row a dot is is how far into the deck it is; a fixed pitch was right while this was a slot between two buttons and left a marooned cluster once it had the width. The forced-dark stylesheet is the one thing here that does not follow the system style — a stage view, read in a dark room — and it now covers the header bar too, rather than leaving a light strip pasted across the top.

  **A talk holds the session awake.** `Gtk.Application.inhibit(IDLE)` is taken when the presenter opens and released in `do_close_request()`. Nothing did this before, so a slide discussed for longer than GNOME's five-minute blank took the audience screen down with it — in an app whose settings measure a target duration in minutes. A cookie of 0 means the session manager refused or is not there, and there is nothing to release. `test_presenter_chrome.py` pins the chrome and the inhibit.

  **Rehearse is the presenter alone.** Shift+F5 (or Rehearse in the menu) opens `PresenterWindow(rehearse=True)`: no audience screen (`NoAudience` takes its verbs), "Rehearsal" in the header, and every slide timed — a slide's time is banked whenever another comes up, and one that was up for less than `rehearsal.MIN_SECONDS` in all counts as passed through. On close it hands the times to the window once, which files them and toasts with Undo. Every talk is handed the last rehearsal (`rehearsed=`), and shows it *beside* the estimate, not instead of it: the slide's own line gets "· 0:52 rehearsed", and the pace readout gets "ahead of / behind rehearsal" once every slide up to the current one has a time. The strip says the same thing in its own format ("48s rehearsed"), through `Sidebar.set_rehearsal_source()`.

  **One screen, two windows.** With a single monitor the audience view no longer fullscreens over the presenter: `SlideshowWindow.open_beside()` gives it a header bar and half the screen at the deck's shape, and the presenter takes half too instead of maximising. Wayland lets a client size a window but not place it, so tiling them is the compositor's (Super+Left/Right). F11 and the header button fill the screen, Escape gives it back (the presenter's Escape still ends the talk), and on one screen the swap button toggles fullscreen. The presenter's two columns are a `Gtk.Paned` held at `SLIDE_SHARE` of the width; in a box the slide column took the thumbnails' own pixel width, which left a half-screen script a few words a line.

  **The clock is read, not counted.** `talk_clock.TalkClock` keeps when it started and what it banked before its last pause, and works elapsed time out from `time.monotonic()` whenever asked. The presenter used to add one to a counter each time a one-second timeout fired, so every late callback was a second lost. P pauses it; the header also shows the time of day and the time on the current slide (which restarts on a new slide, not a new step).

  **Both windows take the keys.** `SlideshowWindow` forwards every key to `PresenterWindow.handle_key()`, because a clicker sends Page Down to whichever window has focus, and the audience screen had no handler. G opens the slide grid, a page of the presenter's own body stack: the room keeps its slide until one is picked, and while the grid is open it keeps the arrow keys for itself.

  **A fade is opt-in, and the system can veto it.** `SlideshowWindow` shows its page in one of two `Gtk.Picture`s in a `Gtk.Stack`: with `PresentationPrefs.crossfade` on, a move to another stop puts the page in the hidden picture and crossfades to it (`CROSSFADE_MS`); otherwise it replaces the page on screen. The same stop shown again — the prefetch landing, the first slide, coming back from blank — is always a cut. `motion.reduces_motion()` is the veto, read at every move: `gtk-enable-animations` off, or `gtk-interface-reduced-motion` at `REDUCE` (GTK 4.20+). The Preferences row says when the system is set that way. This development machine is, and so is a headless `mutter` session, so a screenshot of the fade has to set the property back to `NO_PREFERENCE` first. `test_crossfade.py` pins it.

  **One PDF per talk.** `thumbnails_render.PdfPages` parses the built PDF once; the presenter makes one and hands it to the audience screen, which used to re-parse the deck for every page it drew. Pages are drawn under a lock, one at a time, because the pre-render runs on a thread.

  **Name the output; never try to move the window.** The audience screen picks its monitor with `fullscreen_on_monitor()` on both backends, because `xdg_toplevel.set_fullscreen` takes an optional output and GTK 4 hands a `GdkMonitor` straight through to it. A bare `fullscreen()` passes NULL — "compositor, you choose" — which is the screen the window is already on. The file used to claim `fullscreen_on_monitor()` was "X11-only and silently does nothing on Wayland" and fenced it behind an `is_x11` check, leaving Wayland with a `set_default_size()` to the target monitor's dimensions and then a bare `fullscreen()`: that sets a size, not a position, so the slideshow opened on the editor's screen. The swap button had the same hole — unfullscreen, wait 200 ms, bare `fullscreen()` again, on the belief that GNOME Shell cycles outputs on each such cycle. It does not, and the button moved nothing. **The target is read from the main window, not the presenter**, which is built microseconds earlier and has no output association yet, so `get_monitor_at_surface()` answers None for it. Swap now walks the whole list, so a third screen is reachable.
- `prefs.py` — **the presentation settings, with one owner.** Target duration, speaking rate, the presenter's notes size, Convert on save and the slideshow's crossfade are a `PresentationPrefs` held by the `Application` and shared by every window (`win.prefs`). They were four attributes on each window, two private, written into by the Preferences dialog and the presenter — so a change reached only the window that opened Settings, and a second window went on timing slides at the old rate. `update()` saves and calls every subscriber; a window subscribes to re-time its strip and unsubscribes in `_shut_down()`. **Not in the `destroy` handler**: PyGObject holds a reference to the window, so GTK does not dispose it, and `destroy` does not fire, while the app runs. That is also why a bundle's unpacked copy is now removed in `_shut_down()` — it used to be removed only on `destroy`, so every `.pres` opened left a folder in the temp directory. `test_host_protocols.py` covers the dialogs too now: `SettingsHost`, `PresenterHost` and `ThemeEditorHost` declare what each takes from the window, and none may reach for a private name.
- **Ctrl+Q asks.** `app.quit` runs `Application.quit_when_saved()`, which closes the document windows one at a time through `MainWindow.close_for_quit(on_closed)`. A bare `Application.quit()` ends the main loop with the windows open, so no `close-request` fires and unsaved work went without a question. Cancelling never calls `on_closed`, so the quit simply stops; `test_quit.py` pins it.
- `export_controller.py` — the five export flows (PDF / HTML / images / handout / script) behind one `_ask_save_path()`: dialog, suffix defaulting, writability check. PDF export re-points the build; HTML, images and the handout consume one via `builds.with_current_build()`; the script needs none (see `script_export.py`). When the deck reveals in steps, Export PDF first asks "Every step" or "One page per slide"; the second is `converter.export_slides_pdf_async()`, a separate `reveal=False` render that never touches the build's state, so Present keeps its steps.

**A build writes the PDF and nothing else beside it.** The HTML a build needs on the way goes to one cache file per converter (`converter._html_output()`, deleted by `discard_html_output()` when the window closes), and the CLI writes no HTML at all. It used to go next to the output as `talk.html`, replacing whatever file of that name the writer had — and Export HTML's suggested name was that same file.

**Every deck PDF is tagged.** `pagination.slide_pages_pdf()` writes with `pdf_tags=True` — a write option in WeasyPrint 70, not a render one — so reading order and each picture's alt text (its description, from `image_attrs.description_of()`, with retired alt-text tokens left out) reach the PDF, as do `<title>` and the author from the frontmatter. `test_accessible_exports.py` reads them back with Poppler.

**The Flatpak runs nothing on the host.** Open PDF goes through `Gtk.FileLauncher` (the OpenURI portal) and falls back to opening the folder. The manifest used to grant `--talk-name=org.freedesktop.Flatpak` for a `flatpak-spawn --host xdg-open`, which is a full sandbox escape; `test_sandbox_escape.py` keeps both out.
- `document_controller.py` — the document as a file (what it leans on: `disk_watch.py` notices outside changes, `draft_recovery.py` autosaves and offers back, `pres_folder.py` is a bundle's working folder on disk, `document_questions.py` words every question, `carried_theme.py` offers a bundle's theme): **where it is** (`file_path`, `output_path`, `pres_path`, `pres_temp_dir`, `modified`, and `display_path` / `display_name` / `base_dir` over them), open, save, save-as, autosave, the unsaved-changes question, and the whole `.pres` bundle — unpacking, re-packing, the temp directory. Owns `UNTITLED`. **A save does not always finish before it returns:** a document with no path has to ask for a filename, and that answer arrives through a GTK callback. `save()`, `write_document()` and `save_as_dialog()` therefore take an `on_done` callback, and anything that must not happen until the file exists — closing the window, replacing the buffer — goes there rather than on the line after the call. The return value only says the save has not *already* failed.
  **Frontmatter is rewritten in place.** `frontmatter.set_frontmatter_value()` splices the new value into the block's own span (`frontmatter_span()`) in the original text, keeping indent, quotes, trailing spaces and `\r\n`. It used to measure the block on a `lstrip()`ped copy and cut the real text at that length, so a deck starting with a blank line gained a stray `-` bullet on its first slide.

  **A bundle is let go the moment a plain file is opened.** `load_into_editor()` drops `pres_path` and the unpacked folder when the file it is given is not inside that folder (`pres_folder.holds()`), and `pack_pres()` refuses to pack any folder but the bundle's own. Without both, opening a `.md` in a window that had a `.pres` open had the next build pack the `.md`'s folder — all of `~/Downloads` — over the bundle, and `bundle.pack()`, which now skips the zip it is writing, copied its own growing `.pres~` into itself until the disk filled (1.8.2). `test_bundle_state.py` drives the real controller through it.

  **Changes made elsewhere.** The controller remembers `(mtime_ns, size)` of the file — or the `.pres` — every time it reads or writes it, watches it with a `Gio.FileMonitor`, and re-checks whenever the window becomes active (a portal path may not be watchable). A clean buffer just takes the new version, as one undoable step; a modified one gets the disk banner (`attach_disk_banner()`, beside the build banner) with Reload, or Save if the file was deleted. `write_document()` asks before writing over an outside change, and a build's `pack_pres()` leaves a bundle changed elsewhere alone. **Discard in the unsaved-changes question no longer clears `modified`:** the continuation settles it (closing, or `load_into_editor()`), so a cancelled chooser leaves the words unsaved and closing still asks.

- `settle_clock.py` — **when a keystroke becomes a picture.** One owner for the timing of the typing pipeline: the pause after which the document counts as settled (`SETTLE_MS`), the shorter fuse that sends the slide under the cursor to be laid out (`LIVE_MS`), the cursor poll that decides which slide that is, and `current_slide` itself. The editor reports a buffer change the moment it happens and holds no timer of its own.
- `build_coordinator.py` — **the build's own state** (`built_text`, `building_text`, `converting`, `slide_info`, `thumbnails`, `html_uri`, and the scratch PDF an unsaved deck builds to), when a build runs, what the header chip says, and what runs once it lands (`with_current_build`, `build_for_export`). **What waits, waits for the newest build asked for.** `requested_text` is the text of the last `trigger()`; an action queued by `with_current_build()` / `build_for_export()`, and its busy buttons, stay held while that is not the build that just landed or failed, because the converter is about to start the queued one. `building_text` is read off `converter.building_text`, not the editor — a queued build starts from the text it was asked for, not whatever was typed since. Also owns fold lines, merging the build's answer for every slide with the live render's fresher one for the slide being edited, and the waits held by whoever asked for the build (`wait_for_build`), released together on success and on failure.
- `inspector.py` — right panel with two contexts in a `Gtk.Stack` under the one title it draws: "Deck" (`ThemePanel`) and "Image" (`image_panel.ImagePanel`, the picture under the cursor, whose placement and treatment it writes into that tag's attribute block through `image_attrs`). Which one shows follows where the writer is: clicking a picture opens the image context (`show_image_context()`), moving off it goes back to the deck. Adding a context means a page and a matching `show_*_context()` method.
- `theme_panel.py` / `theme_editor/` / `theme_manager_ui.py` — the deck's settings, the theme chooser dialog and the editor UI. **One setting, one home.** Theme, aspect ratio and logo belong to the document: the panel changes them and `PanelController._sync_frontmatter_key()` writes them into the frontmatter of any deck that pins one, through `frontmatter.set_frontmatter_string()`, which keeps the first way of writing the value that reads back as it (after a bare `key:`, `key:dark` is not YAML and would have taken the whole block with it). **The logo too (#23):** a deck with a `logo:` key renders that and nothing else (an empty one means none), and the app's logo is for decks without the key. The panel asks the window first (`set_document_logo_handler()`): on a deck with the key, a chosen picture is copied into its `assets/` and the key rewritten; otherwise it is the app's logo, as before. The size slider is `converter.logo_scale`, read by `build_css(logo_scale=)` and kept in the editor prefs; it used to store a number nothing read. The size is the app's: the deck has no key for it. Target duration, speaking rate and "Convert on save" belong to the app and live only in Preferences. Both sets used to appear in both places, in different widgets, and only one of each pair worked: frontmatter outranks the app setting (`converter._render_context()` reads `meta.get("theme", self.theme)`), so on a deck pinning `theme:` the Preferences grid moved, a build ran, and the slides came back unchanged. For the same reason the panel is told what the *document* renders at, not what the app is set to — `PanelController.sync_to_document()`, on open and on every settled edit.
- **Themes have one dialog and one editor.** `ThemePanel`'s chooser is an `Adw.NavigationView`: "Themes" picks one, and "Manage Themes" — `theme_manager_ui.build_themes_page()`, which used to be the third page of Preferences — is pushed onto it. Preferences is for settings; a library of content is not one, and while it lived there a writer chose a theme in the inspector and made one two dialogs away under a different menu. The manage page is handed a *refresher* (anything with `refresh_themes()`; in the app, the panel), rather than reaching back through a reference to the open Preferences dialog that the window used to stash for it.

  `theme_editor/` holds one dialog. There were two — a four-step wizard that was the only door, *including* the Edit door, and a full-field `ThemeEditorAdvanced` reachable solely through a "Skip to advanced editor…" button in the wizard's footer — implementing `_on_install`, `_on_export_zip`, `_validate_slug`, `_render_preview`, `_collect_theme_json`, `_write_to_dir` and `_show_error` twice, and already drifted: the advanced editor's docstring claimed an entry point nothing constructed. A wizard is for a one-off sequential task; editing a theme is one object with a dozen properties, revisited a field at a time. The steps are groups on one `Adw.PreferencesPage` and what the second dialog held is behind `Adw.ExpanderRow` disclosures.

  **The wizard reset the theme it was asked to edit.** Its presets, fonts and cover styles were `Gtk.ToggleButton` groups whose initial `set_active` fired during construction, so opening Edit on a user theme replaced its palette with Classic, its body font with IBM Plex and its cover with the dark one before anything was touched. Presets are plain `Gtk.Button`s now — an action that fills the fields in, never a mode the dialog is in. For the same reason a new theme's identifier follows its name through a `_slug_touched` flag rather than a comparison against the slug the dialog opened with, which stopped following after one keystroke: typing "My Theme" left the identifier at `m`.

- The theme editor is an `Adw.Dialog`. It was an `Adw.Window` for a taskbar entry, but it was also modal and transient, so it never behaved like the independent window that justified it.
- `session.py` — persistence: window state, recent files, editor prefs, recovery files.

- `i18n.py` — **the window's words, in the writer's language** (decision 0019). Every piece of interface text in the frontend goes through `_()`, or `ngettext()` when it counts something, and is formatted with named placeholders: `_("Could not save: {error}").format(error=e)`, never an f-string, which a translator could not see whole. Text in `ui/*.blp` is marked the same way but translated by GTK through the C library, which `bind_for_gtk()` points at the same catalogue; it needs an installed locale other than `C`. The catalogue is looked up on the first call, so a module may translate at import. It is found in `share/locale` beside the installed package, or in `$PRESENCE_LOCALEDIR`. `slides/` and `model/` stay English, so the CLI and the window agree. **`_` is the translation function in every frontend module**, so a handler declared `def f(self, *_)` or a `for _ in` loop in a function that also calls `_()` breaks it; use `*_args` and `_i`. `tests/i18n_scan.py` decides what counts as interface text, and `test_translations.py` fails on an unmarked string, a placeholder that does not match its `.format()`, a hidden `_`, a stale `po/presence.pot`, or an incomplete language. After changing interface text, run `build-aux/update-translations.sh`; `po/README.md` is the translators' guide. The Flatpak installs with pip, so the manifest compiles the catalogues with `build-aux/compile-translations.sh`; meson does it through `po/meson.build`.
- `welcome.py` — **what a window shows before it holds a document.** The app started with no file opens on `WelcomePage`: an `Adw.StatusPage` with Start new (the default starter, in this window), Open… and the five most recent decks. `MainWindow.show_welcome()` puts it up and hides the header controls and disables the actions that act on a document (`_DOCUMENT_ACTIONS`); `set_document_title()`, which every way a document arrives calls, takes it down. A window made any other way — Ctrl+N, a starter, a restored draft — starts on the editor. The app does not reopen the last file of the previous session; `session.py` no longer records one. `test_welcome.py` pins it.

**Autosave keeps every document.** A recovery file is keyed by the path of the document it belongs to (`recovery_path_for()`). A document that has never been saved has no path, so a draft autosaves under a token of its own (`session.untitled_recovery_path()`), held by its `DocumentController` for as long as the document has no name, and dropped the moment it gets one.

Two places offer one back. `DocumentController.open_file()` asks about a newer autosave of every file it opens — from the welcome page, the file manager, the command line, Open… or the recent list. `OpenController.start_recovery()` has `DraftRecovery` offer an abandoned draft once per launch, from an idle that runs once the window is up. A draft that comes back **never replaces a document the window is already holding**: it is a second document, so it gets a window of its own (`DocumentHost.new_window()`). On the welcome page the window holds nothing, so the draft comes back there.

Three answers, not two, because a draft with no name has no document to be compared against later: **Not now** leaves it for the next launch, **Discard draft** is a choice that has to be made, **Restore** brings it back still unsaved. The directory is swept once per launch (`session.prune_recovery_files()`, 30 days), so drafts for documents since renamed or deleted do not stay on disk for good. `test_recovery.py` pins all of it, the session-level checks included.

**Slide bands.** Separator lines are the document's real structure, so the editor draws a rule at each one naming the slide it opens (`SlideBands`), and the `presence-separator` tag opens the vertical space that rule floats in. **Bands come from the model (#17)**: `Editor.deck()` is the published reading of the buffer, and a band is drawn at each slide's `opening_line`, a divider tag on each of `separator_lines` and a step tag on each `step_marker_lines`. The editor used to keep its own regexes, which did not know about code fences, so a `---` inside a code block, or a longer rule that is not a divider, drew a band for a slide the strip did not have. They also tagged the blank line above a divider as if it were the divider. An edit that opens or closes a fence flips lines far below it, so `MarkupTags.retag_changed()` re-tags every line whose divider or step status changed, not only the lines typed on. The `---` stays visible and editable — hiding it would mean invisible text the cursor can fall into. This replaced the gutter number badges, which said the same thing twice.

**Overlay coordinates.** `buffer_to_window_coords(TEXT, …)` already accounts for the view's top margin and the view sits at the overlay's origin, so `_LineOverlay._line_y()` needs no further adjustment. The deleted badge code added `top_margin` here and drew a margin too low.

**The fold marker.** A slide is a fixed 1280x720 box with `overflow: hidden`, so a layout knows exactly where each slide runs out of room. `renderer.py` stamps every block with `data-src-line` (slide start line from the model's `Slide.start_line`, plus the block's line within the slide), and after layout `pagination.measure_folds()` walks WeasyPrint's box tree for the topmost block crossing the slide's text area. Both the build and the live render measure this, from the same engine, so they agree; `BuildCoordinator` keeps the live answer for the slide being edited and the build's for the rest, which is why the rule now moves as you type rather than waiting for a build. The editor draws it anchored to a `Gtk.TextMark` so it follows the content while you edit. Measured against the content box, not the page edge, because themes reserve the lower padding for the slide number and progress bar.

**Holding part of a slide back.** A slide arrives complete, so the room reads
all six bullets in two seconds and stops listening while the speaker is still
on the first — which is the presenter view's script-first design arguing with
the deck it renders. `+++` on its own line holds the rest of the slide back;
`reveal: lists` (frontmatter, or `<!-- reveal: lists -->` on one slide, and
`<!-- reveal: none -->` to opt out) steps a list item by item instead.

**A step is a page, not a re-render.** The slide is laid out once, and each
step is that one fragment with the blocks that have not arrived yet carrying
`.not-yet` — `visibility: hidden` in the generated stylesheet, which WeasyPrint
keeps the box for and paints nothing of, and does not put in the PDF's text
either. So the blocks that *have* arrived cannot move as the rest lands, the
fold and the fragmentation check give the same answer at every step, and
`choose_layout()` sees one slide however many times it is written out. A theme
may redefine `.not-yet` — dimming what is coming instead of hiding it is a
house style's decision — and `[data-step]` is on the slide div to key it on.

**The markers are removed whether or not anything acts on them.** `+++`
becomes a *blank line*, never nothing: every line after it is a fold
measurement and an editor position. Between blocks a blank line is already
there, so a slide with markers renders exactly as the same slide without them —
`tests/test_reveal.py` pins that identity. Between two list items it does not,
which is the whole reason the list directive exists rather than asking the
writer to put `+++` between bullets. The same applies to `<!-- key: value -->`
directives, which `strip_slide_directives()` now takes out: raw HTML is off in
the renderer, so an unremoved one reached the slide as that literal text.

**Text reveals; pictures do not.** A step is marked on the blocks the renderer
stamped, and `extract_images()` takes image tags out of the Markdown before any
of that, so an automatically placed picture carries no source line and arrives
with its slide. Steps run in document order across a `|||` split, which is the
order they were written in rather than column by column.

**Stops, not slides.** The advance key moves through *stops* — one per slide
until a slide reveals, then one per step — and everything that describes the
talk goes on counting slides: the script, the schedule, the progress dots, the
title, the timing. `presenter/stops.py` builds both lists off
`slide_info["step_pages"]`, `SlideshowWindow` deals only in stops
(`show_step()`), and the presenter keeps `_pos` (stop) beside `_current`
(slide). Right/space walk steps; **Down and Up move by slide**, past whatever
it is still holding back. The "Next" pane shows the next *stop* and renames
itself "Next step" when that is what it is — its picture comes off the built
PDF by page, because the strip's thumbnails are per slide and cannot answer
for a step.

**What steps and what collapses.** The PDF and the HTML deck are the talk as
it was given, so they carry a page per step — a stepped PDF is also what you
present from on somebody else's laptop. The exported images and the handout
are materials *about* the talk and take each slide complete, one per slide;
both index by `slide_info["page_index"]`, which is now **the page showing the
slide complete — its last step** — so neither needed changing.

**A PDF page is not a slide, so the PDF drops the pages that are not slides.** WeasyPrint fragments a block that does not fit rather than clipping it, so a slide with too much text emits a continuation page — a headerless remainder starting mid-sentence, sometimes followed by a page carrying nothing but the theme's footer — and the deck's page count exceeds its slide count. No CSS fixes the fragmentation: `overflow: clip`, `break-inside: avoid` and a `max-height` wrapper were all tried.

`slides/pagination.py` owns what is read back off a laid-out page, because both engines need it and the CLI must not import GTK. `slide_page_indices()` reads the `data-slide-index` stamps off the box tree and records, per slide, the page it starts on. `slide_pages_pdf()` then writes the PDF from exactly those pages and returns the bytes **together with the page numbering inside them** — `range(n_slides)` when the trim succeeded, the original list when it could not, so nothing downstream has to assume which it got. That list lands in `slide_info["page_index"]` and is what the thumbnail strip, the image export, the handout and the slideshow all index by.

The trim is the fix for the one artifact that used to ship the fragments. Every other consumer already skipped them; `export_controller._write_pdf()` re-points the build's output and hands the file over as-is, so the deck a writer mailed to somebody was the only place the half-sliced remainders and the blank footer page showed up. A slide is `overflow: hidden` — it shows what fits — and the file now says the same thing.

**Two ways a slide runs out of room, and neither implies the other.** `measure_folds()` (also in `pagination.py`) finds the topmost block crossing the slide's *text area*, which is above the page edge because themes reserve the lower padding for the slide number and progress bar. `fragmented_slides()` finds the slides that needed a second page. A long paragraph usually trips both; **a long list trips only the second** — it breaks cleanly between items at the page edge, so nothing on the slide's own first page crosses anything, and the fold is silent about the one slide that actually lost content. `slide_info` therefore carries both `fold_line` and `clipped`, and the strip's badge and the warning are built from the union. `test_build_warnings.py` pins the list case; if it ever starts failing, the fold has become sufficient and the union can go.

Folds are still read per slide rather than per page, off each slide's own first page, since walking the pages in order would blame a slide's overrun on the next slide and leave the one that really overflowed unmarked — and they are measured on the untrimmed document, the only place the overrun is still visible.

**What a build says out loud.** Four things go wrong without changing how the slide looks: a slide overflows, a picture's path does not resolve, a picture is somewhere the deck may not load from (see `sources.py`), and a theme named in the frontmatter is not installed. All three used to be silent somewhere. `slides/diagnostics.build_warnings()` composes one sentence per fact from `slide_info`, which both engines fill the same way; the CLI logs them (Python's `lastResort` handler puts a `WARNING` on stderr with no logging configured, which is why `cli.py` needs no change to print them) and `BuildCoordinator.on_complete()` puts them in the window's banner. A missing picture is asked about separately from `image_aspect()`, which answers `None` for a broken path and a perfectly good remote URL alike; `utils.image_is_missing()` reports local files only.

**An uninstalled theme is a typo, not a refusal.** Both engines fall back — to the app's default, then to whatever is installed — and say which palette they used. They used to disagree completely: The window silently took `next(iter(all_themes.values()))`, which is alphabetical, so a deck pinning `theme: clasic` came back in Academic with nothing said, while `slides/convert.py` raised and produced no deck at all. Same document, same typo, two answers.

**The keys GNOME reserves.** Ctrl+P is Print, and the nearest thing this app has to Print is Export PDF — which writes exactly the file Print-to-file would — so that is what it runs; Ctrl+Shift+E still works because it is what this app taught. Present moved to F5, which is what every other deck tool starts a slideshow with. The shortcuts reference is on Ctrl+? (F1 stays bound only because Presence ships no help manual for it to open), and Settings on Ctrl+comma — bound from `window._setup_actions()` rather than from `application.py`. `shortcuts.py` lists a row's alternates space-separated, which is GTK's own accelerator syntax; `test_shortcuts.py` asserts every bound key appears there and `test_header_controls.py` asserts each key reaches the right action, because a reference will happily document a wrong binding.

**One owner per fact.** The three controllers used to keep their state on `MainWindow` and reach in for it — 47 distinct `win._private` names between them, `BuildCoordinator` alone touching 29, all through an untyped `def __init__(self, window)`. That was not a separation; it was the same god object with the code moved to other files, and it is why `_slide_w`/`_slide_h` could be written on every build and read by nothing for as long as they were. Each fact now lives with the class that changes it, and the window *asks* (`self.documents.file_path`, `self.builds.html_uri`). What the controllers get back is a small public surface, the one their Host protocols name, and nothing private: each other (`documents`, `builds`, `slides`, `panels`, …), the widgets they fill, `prefs`, and a few verbs such as `show_toast` and `new_window`. `grep -ho "win\._[a-z_]*"` across the controllers must come back empty; `test_window_wiring.py` checks the other direction, that every `self.documents.X` and `self.builds.X` in `window.py` resolves on the class behind it.

The two exceptions are deliberate. `MainWindow._file_path` and `._modified` survive as **read-only properties** forwarding to the document controller, because `application.py` reads both when deciding whether to reuse a window. Read-only is the point: a write raises rather than silently shadowing the owner's copy, which is exactly how the stale `win._modified = False` in File > New was caught.

The header chip is the window's widget — the window builds and packs it — but everything it *says* comes from the coordinator, so its parts are handed over once with `attach_chip()`.

**The seam is written down.** Each controller declares a Protocol for the window it takes — `BuildHost`, `DocumentHost`, `ExportHost` and so on — at the top of its own module, so what it needs is next to what needs it. `tests/test_host_protocols.py` checks both directions: everything a Host promises, `MainWindow` provides; everything a controller reaches for, its Host declares. The second direction is the one that stops the seam growing back, one perfectly reasonable attribute at a time.

**Nothing forwards.** The window used to carry nineteen one-line methods that existed only so it could hand a call to a controller — `_trigger_convert`, `_update_build_chip`, `_with_current_build`, `_on_export*`, `_save`, `_autosave` and the rest — and twelve of them had no caller outside `window.py` at all. Actions, accelerators, the header chip's click, the Export popover's rows, the converter's three signals and the autosave timer are all bound straight to the controller method now. Seven one-liners remain and each has a reason: `open_file` and `restore_autosave` are called by `application.py`; `_file_path` and `_modified` are the read-only properties that same file reads; `_on_destroy` is a GTK signal handler; and `_on_save` and `_on_save_as` **absorb arguments** — a `Gio.SimpleAction` calls its handler with `(action, parameter)`, and `save(on_done=None)` bound directly would take the action as its continuation and call it once the file landed. Where the controller's own method already ends in `(self, *_)` — `trigger()`, `export_pdf()` — the action is bound to it and there is no window method at all.

**Not a type checker, and here is why.** `MainWindow` inherits from `Adw.ApplicationWindow` and PyGObject ships no stubs, so mypy sees the base as `Any` and `MainWindow` satisfies *every* Protocol vacuously — a bogus member added to `BuildHost` produces no error at `BuildCoordinator(self)`. The Protocols are the statement of the contract; the test is its enforcement, and it is mutation-checked in both directions. (A one-off mypy run over the seam was still worth it: it found five places where `display_path` — `Path | None` — was passed where a `Path` was required, all now narrowed at the point the path is known.)

**Sentence case, and the document's own name.** Dialog titles are sentence case ("Save as", "Open file", "Choose export folder"), which several were not; the primary menu's About item names the app ("About Presence") and is the only place that does. A window title is the document and nothing else — `set_document_title()` sets just the name, where it used to append " — Presence", and the presenter and audience windows are "Presenter" and "Slideshow". The shell already says which application a window belongs to.

**Two verbs.** Save writes the Markdown; Export writes a deck for someone else, with the format (PDF / HTML / images) as the choice inside it. The build between them is not a user-facing concept — the header chip is the only place it surfaces. Opening or revealing the working PDF is about the build rather than about handing a deck over, so it lives in the menu, not under Export.

**When a PDF build runs.** Saving does not build, and building does not save. A build happens when the document is opened, when it is explicitly asked for (the header status chip, Ctrl+Return), before anything that consumes the output (Present — the button and F5 alike — Export HTML/Images/Handout, Open PDF, all routed through `BuildCoordinator.with_current_build()`; Export PDF goes through `build_for_export()`, which always builds because the deck may be current and still need writing to the chosen path), and on every save only if the user enables "Convert on save" in Settings. The header chip reports whether the built PDF still matches the document, comparing text rather than tracking a modified flag. Nothing is greyed out waiting for a build: Present and Export build on demand.

**What a build reads.** The editor's buffer, always — `BuildCoordinator.trigger()` hands `converter.convert()` the text and gets out of the way. It used to hand over a *path*, and so had to write the buffer over the file on disk before every build: pressing Present, or exporting an HTML deck, silently committed the writer's unsaved edits. A deck with no path got a temporary copy of itself written out to be read straight back. Neither exists now; an unsaved deck gets one scratch `.pdf` (`BuildCoordinator._scratch_pdf()`, reused until the deck is saved) and nothing else. Two consequences worth keeping straight: `trigger()` can no longer decline to start a build, so callers taking a busy indicator just take it and go (`build_for_export()`); and the base directory relative image sources resolve against comes from `documents.base_dir`, the Markdown's folder, never from the output — Export PDF re-points the output at wherever the writer chose to save, and the pictures are still next to the Markdown.

**Waiting shows where it was asked for.** A control that starts work it cannot finish on the click says so in place — `BusyIndicator` swaps the button's icon for a spinner — rather than leaving the writer to find a spinner in the header chip at the other end of the bar. Waits are counted, not flagged, because an export holds one for the build and another for the rasterizing thread and the two overlap. Every path that takes a wait must release it, including the one where `trigger()` never starts a build because the save was refused.

**One clock, and words and picture published together.** The row under the cursor does not wait for a build: `converter.render_slide_async()` lays that one slide out on a worker thread and the picture goes straight to the strip. What decides *when* any of that happens is `SettleClock`, and it is the only thing that does — a keystroke used to fan out across five timers in two files, two of them racing, and the race was settled by a live frame reaching into the window's pending sidebar source, cancelling it and running its callback early with the frame's own, older text.

The invariant now is that **a frame is only ever handed to a strip whose rows were read from the very text that frame was laid out from** — the frame's slide indices have to be the rows the strip is showing. So a frame does one of three things: its text is what the strip already shows, and the picture goes over; its text is the newest there is, and the words go first and the settle timer has nothing left to do; or it is neither, the writer typed on while it rendered, and it is dropped, because that same keystroke armed a render of the newer text `LIVE_MS` away. The third case is what the old ordering got wrong — it forced the strip *back* to the frame's older words — and it healed itself on the next frame, except when that frame failed to render, which left the titles and timings one edit stale with nothing on screen saying so. `test_settle_clock.py` pins all three, and the mutation that restores the old ordering fails it.

A buffer replaced wholesale is not an edit and is not debounced: `Editor.set_text()` blocks its own change handler, so opening, recovering, reordering and rewriting a frontmatter key all say `clock.document_replaced(text)` and the strip, the inspector, the word count and the header chip come up at once. The cursor poll is the backstop for a caller that forgets — it reads the buffer rather than trusting what it was last told.

**There is no slide canvas.** A second pane used to show the slide under the cursor at reading size. The strip does that now, at whatever size the slider is set to, so the pane, its F8 toggle, its persisted divider position and `preview.py` are all gone and the editor has the width back. What outlived it is the render behind it: `render_slide_async()` still feeds the strip's live row and the editor's fold marker, and `live_render_width()` is now simply the thumbnail size in device pixels — `None` when the strip is put away or Poppler and Cairo are missing, which is the only thing that stops the render happening.

**Why the size can be a slider.** Thumbnails are rasterized once per build at `thumbnails_render.THUMB_W`, which is twice `THUMBNAIL_MAX`, and scaled down by `GtkPicture`. So moving the slider is a relayout, not a re-render of the deck — and the doubling is also what a 2x display needs at full size. Break that inequality and dragging the slider either blurs the strip or starts rebuilding on every move; `test_slide_strip.py` pins it. The strip's own width follows through `sidebar_width()`, which the window feeds to *both* `min_sidebar_width` and `max_sidebar_width` — an `AdwOverlaySplitView` otherwise sizes its sidebar as a fraction of the window and the maximum alone will not widen it — and to the breakpoint that collapses the strip to a drawer.

## Slide syntax (key separators)

| Syntax | Effect |
|---|---|
| `---` on its own line | Slide separator |
| `\|\|\|` on its own line | Two-column split within a slide |
| `^^^` on its own line | Speaker notes separator |
| `+++` on its own line | Reveal step; the rest of the slide waits |
| `![description](src)` | Image; the slide decides where it goes |
| `![description](src){tokens}` | …unless the block overrules it |
| `<!-- class: quote -->` | `data-class` on the slide, for a theme to style |
| `<!-- background: #0a3d62 -->` | One slide's background, a checked colour |
| `<!-- number: off -->` | This slide shows no number; the others keep counting |
| `footer:` in the frontmatter | A footer on every slide but the cover |
| `<!-- agenda -->` on its own line | The deck's sections, as a numbered list |

The variants, the footer and the number are applied in `html.py` at the
dispatch site, beside the stamps (`stamps.variant_attrs()`, `furnish()`), so every
layout gets them. A background that is not a colour is left out and the build
says so (`diagnostics.background_warning()`), because the slide that results
looks deliberate. The rules that paint them are last in the generated
stylesheet; `THEME-CONTRACT.md` says what a theme gets.

**The agenda** (`slides/agenda.py`). A section is a slide whose first
heading, outside code, is a single `#` (`Slide.section`); the deck's
sections (`Deck.sections`) leave out the cover and any slide that holds an
agenda, so an "# Agenda" heading is not one. `html.py` swaps the marker for a
placeholder word on the same line before rendering (`agenda.mark()`), so no
line after it moves and the fold still names the right one, then replaces the
placeholder's paragraph with `ol.agenda` carrying its `data-src-line`
(`agenda.fill()`). The marker has no colon, so it is not a directive and
`strip_slide_directives()` leaves it. An agenda with nothing to list is left
empty and `diagnostics.agenda_warning()` says why. Recorded before the
`only_index` skip, like the picture warnings, because it is a fact about the
deck.

`reveal: lists` — in the frontmatter for the deck, or `<!-- reveal: lists -->`
for one slide — steps every top-level list item instead. A slide may opt out
of a deck-wide setting with `<!-- reveal: none -->`.

**The image attribute block.** Space-separated, order-insensitive, on the
image's own line — a fold is a line number, so the pre-pass that strips the
block may never change the line count. Unknown tokens are ignored, so a typo
costs the treatment rather than the picture.

| Group | Tokens |
|---|---|
| Placement | `left` `right` `top` `bottom` `background` `full` |
| Fit | `cover` `contain` |
| Alignment | `align-left` `align-right` `align-center` `align-top` `align-bottom` |
| Opacity | `opacity0` … `opacity100` |
| Tint | `tint-navy`, `tint-#0a3d62` |
| Filter | `bw` `greyscale` `sepia` `blur` (or `blur12`) `lighten` `darken` |

`background` fills the slide behind the words; `full` fills it *instead of*
them — the slide becomes the picture and its text is not rendered at all,
rather than being covered over. Filter is exclusive: one named effect per
picture, optionally tinted.

**Alignment applies under both fits, and that is not a detail.** It reads as
"alignment does nothing" the moment it does not. Under `contain` it sets
which edge the letterboxed picture rests against, and all four directions
always do something. Under `cover` it anchors the crop, so a picture can only
move along the axis it actually *overflows* — a wide picture in the tall
half-slide panel crops horizontally, and `align-top` is therefore inert on
it, correctly. `html.py` used to emit `data-img-focal` only when the fit was
`cover`, which silently dropped alignment in the one mode where every
direction works; `test_image_treatments.py` pins the contain case in all
three layouts.

**Colour is baked into the pixels; arrangement is not.** WeasyPrint 70 drops
CSS `filter` and every blend mode at parse time (measured, and recorded in
THEME-CONTRACT.md), so there is no stylesheet answer to greyscale, sepia,
blur, lighten, darken or tint. `image_effects.apply_img_effects()` re-encodes the
file with Pillow and returns a data URI, cached on the file's mtime *and the
treatment* — the live render lays out the slide under the cursor on every
pause in typing, and would otherwise re-encode a photograph once a keystroke.
Everything a theme could reasonably disagree with goes the other way: fit and
alignment as `data-*` attributes, opacity as `--p-img-opacity`, because an
inline declaration outranks every selector. `test_image_treatments.py` pins
both halves, including that no CSS `filter:` is ever emitted.

Treatments apply in every layout, not just the lone picture: the flanking
pair and each gallery cell carry their own. That was a real gap — the pair
had no fit, alignment or tint and the gallery passed the constants — and
per-picture controls that worked in one arrangement of five would have been
worse than none.

## Theme system

**Installing never replaces a different theme.** `install_theme()` stages the copy beside the themes folder, reads its slug, and only then decides where it goes: a theme with the same slug is replaced only with `replace=True` (otherwise `ThemeExistsError`, which the manage page turns into a "Replace?" alert and the CLI into `--replace`; the theme editor passes `True` because `_validate_slug()` already asked), and a folder-name clash with a *different* slug gets a new folder instead. A theme zip must hold exactly one folder and nothing loose at its root. It used to unpack into whatever its first entry named and `rmtree()` any folder in the way.

**A deck can carry its theme.** `theme_loader.with_deck_theme()` adds the theme in a deck's own `theme/` folder to the installed set, *beneath* it — an installed theme of the same slug wins. Both engines call it, so a bundle from another machine renders in its own palette in the window and the CLI alike, with no "not installed" warning. Opening a bundle whose theme is not installed offers Install in a toast (`DocumentHost.show_toast(button=, on_button=)`), not a dialog: the deck already looks right without an answer.

Themes live in `~/.local/share/presence/themes/` (user) or the system data dir. Each theme is a directory containing `theme.json` and optionally font files and a `theme.css`. Colour values in `theme.json` are validated in `css.py` before interpolation into CSS.

**The contract is written down, in `THEME-CONTRACT.md`.** What a theme owns (everything the generated stylesheet sets — its `theme.css` is appended last and wins ties), what it does not (the layout *classification* in `layout.py`, which needs a word count and an image's aspect ratio; and the six things `html.py` writes as inline styles), the four invariants that keep `pagination.py` able to read a slide back off the page, and the measured list of what WeasyPrint 70 does and does not understand, which `build-aux/css_support.py` re-measures after an upgrade. That last part exists because the alternative is folklore: Tokyo's `theme.css` blames WeasyPrint for dropping a gradient that renders fine.

**The contrast bar is not one number, because the fields do not paint the same things.** `accent` reaches `strong` and `a` at body size as well as h1–h3 and the table header fill, so it is held to `theme_editor.CONTRAST_AA` (4.5:1) — relaxing it to WCAG's large-text bar to make a failing palette pass would have been wrong. `heading_color` paints only h1–h3 (54/39/30px at weight 800–900) and `title_accent` only the 79px cover h1, so both are large text at 3:1. `accent2` is declared in the generated CSS and used by nothing there — it is live only in themes' own `theme.css`, for borders in most and for `em` in some, so it is graded only where a stylesheet sets a `color:` from it. The editor's strip reports three pairings; `theme_manager_ui` flags a sub-AA accent on the theme's own row in the manage list, importing `CONTRAST_AA` and `_contrast_ratio` from `theme_editor` rather than restating them. `tests/test_theme_editor.py` pins every preset and every built-in.
