# Presence

Write your talk in Markdown, see the slides as you type, and present them.
Presence is a slide editor for the GNOME desktop, heavily inspired by iA Presenter.

![The Presence editor](screenshots/Editor.png)

## Features

- **A guide to start with.** The first launch opens a deck that explains Presence by being one. F1 brings it back.
- **Live preview.** Slides are separated by `---`; the preview follows what you type.
- **Themes.** Several built in, plus a theme editor for designing your own. A `.pres` bundle carries its theme with it, so a deck opens the same on another machine.
- **Automatic picture layout.** Pictures are placed from the slide's own content. When you want control, add an attribute block, for example `![a red barn](barn.jpg){background contain opacity70 sepia}`. You can also paste pictures straight in.
- **Presenter view.** Speaker notes, a timer, a slide grid (G) and pause (P). Hold L to point at something on the audience's screen, or drag over a part of the slide to zoom in on it. With one monitor, the audience view opens in a window beside the presenter.
- **Rehearse.** Shift+F5 times every slide and shows the real timings next to the estimate.
- **Export.** PDF (tagged, with alt text), images and handouts.
- **Command line.** `presence-cli` converts a deck without GTK, and can watch a file and rebuild it.

![Presenter view](screenshots/Presenter_view.png)

## Install

Presence is distributed as a signed Flatpak repository. Open
<https://rorynuijens.github.io/Presence/> and choose *Install Presence*, or run:

    flatpak install --user https://rorynuijens.github.io/Presence/Presence.flatpakref

GNOME Software then keeps it up to date. Only tagged releases are published, never `main`.

## A note on how this was made

Presence is written almost entirely with Claude Code. It started as a way for me to practise prompting, learn about software deployment, and build an app I actually use. It is early software: expect rough edges, and keep a copy of anything important. Presence also saves recovery files in case it crashes.

## Writing themes

Writing a theme is documented in [THEME-CONTRACT.md](THEME-CONTRACT.md): the `theme.json` fields, the markup a stylesheet is aimed at, and which CSS the rendering engine understands.

## Working on Presence

- [`docs/ROADMAP.md`](docs/ROADMAP.md): what has shipped and what is next.
- [`docs/decisions/`](docs/decisions/): one short note per decision that shapes the app, and why.
- [`CLAUDE.md`](CLAUDE.md): setup, conventions and how the code is laid out.

Presence has no AI features, by design ([decision 0002](docs/decisions/0002-no-ai-features.md)).

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).

The themes that come with Presence are under [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/): use and change them for anything. Their fonts are under the SIL Open Font License, which is in each theme's `fonts/` folder.
