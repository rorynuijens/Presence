# Security policy

## Supported versions

Only the [latest release](https://github.com/rorynuijens/Presence/releases/latest)
gets security fixes. A fix comes out as a new release; older ones are not
patched. The Flatpak repository always offers the latest.

## Reporting a vulnerability

Please do not open a public issue. Report it privately instead:
**[Report a vulnerability](https://github.com/rorynuijens/Presence/security/advisories/new)**.
You need a GitHub account.

It helps to include:

- the version of Presence, and whether you run the Flatpak or a source install;
- the smallest deck, theme or `.pres` bundle that shows the problem;
- what happens, and what you expected instead.

## What to expect

Presence is maintained by one person in spare time. I aim to reply within a
week, as a best effort. If the report is confirmed, I will fix it in a new
release and publish an advisory, crediting you unless you would rather not be
named. There is no bug bounty.

## What counts

A deck, a theme or a `.pres` bundle can come from a stranger, so Presence
treats all three as untrusted. It is a vulnerability if one of them can:

- run code or start a program on your computer;
- read files outside the deck's own folder and the theme folders, once the
  deck is saved;
- load anything from the web without your permission, or reach your local
  network at all;
- write outside the folder it is unpacked into;
- get past the limits on what a picture or a zip may unpack to.

So is anything that lets the Flatpak run something on the host, or reach files
its permissions do not cover.

These are by design:

- a site learning that you opened a deck, after you allowed its web pictures;
- a draft that has not been saved yet reading a local file it names.

The reasoning is in [decision 0026](docs/decisions/0026-a-deck-is-untrusted.md)
and [decision 0009](docs/decisions/0009-flatpak-file-access.md).

## Dependencies

A bug in WeasyPrint, Pillow or another library is best reported to that
project. Do report it here as well if Presence ships an affected version or a
deck can reach the bug.
