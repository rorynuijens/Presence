# Translating Presence

Presence's window is translated with gettext, and so is what a build has to
say in it. `presence-cli` is English; see `docs/decisions/0019-translation.md`.

## Adding or updating a language

1. Add the language code to `LINGUAS`, one per line, and create its file:
   `msginit --input=presence.pot --locale=xx --output=xx.po`.
2. Translate every entry. A file with untranslated or fuzzy entries fails
   `tests/test_translations.py`.
3. Check it: `msgfmt --check --statistics -o /dev/null xx.po`.
4. Try it from a checkout:

   ```bash
   build-aux/compile-translations.sh _locale
   PRESENCE_LOCALEDIR=_locale LANGUAGE=xx .venv/bin/python -m presence
   ```

After changing interface text in the code, run
`build-aux/update-translations.sh`. It extracts `presence.pot` from the files
in `POTFILES` and merges it into every language.

## How to write a translation

- **Sentence case.** Capitalise only the first word and proper names, as
  GNOME's guidelines ask: "Export handout", not "Export Handout". Follow your
  language's own rules where they differ, as German does for nouns.
- **Keep every `{placeholder}` exactly as it is.** `{name}` and `{count}` are
  filled in by the code. Move them wherever your sentence needs them, but do
  not translate, rename or drop them. `{ratio:.1f}` keeps its `:.1f`.
- **Plurals.** An entry with `msgid_plural` has one `msgstr[n]` per form your
  language has, as its `Plural-Forms` header says.
- **Keys and syntax stay as written.** `Ctrl+O`, `F5`, `---`, `^^^`, `|||`,
  `+++`, file types such as `.pres` and `theme.json`, and the image tokens
  (`left`, `sepia`, …) are what a person presses or types.
- **Comments that start `Translators:`** above an entry say what it is for.
- Use the terms your language's GNOME team uses (Save, Cancel, Preferences),
  so Presence reads like the rest of the desktop.

## Dutch

`nl.po` was drafted for 1.10. A native speaker reviews it before each
release that changes it. Terms: *dia* (slide), *presentatie* (deck),
*sprekersnotities* (speaker notes), *spreektekst* (script), *presentator*
(presenter), *thema* (theme), *opbouwen* (build), *van internet* (from the web,
never "van het web"; a page is still a *webpagina*). What the audience sees is
the *presentatie* too, and it is the *scherm* that turns black or white; never
the "publieksscherm".

## Form of address

Dutch speaks to the writer as "je" and "jou", not "u".
