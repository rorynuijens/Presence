#!/bin/sh
# Re-extract the window's strings into po/presence.pot and merge them into
# every po/<lang>.po listed in po/LINGUAS.  Run from the top of a checkout
# after changing interface text; test_translations.py fails until you do.
set -eu
cd "$(dirname "$0")/.."
# gettext 1.0 asks git for the files' dates, which is slow and noisy; the
# option to stop it does not exist before 1.0.
no_git=""
if xgettext --help | grep -q -- --no-git; then no_git="--no-git"; fi
xgettext $no_git --package-name=presence --from-code=UTF-8 --language=Python \
    --keyword=_ --keyword=N_ --keyword=ngettext:1,2 \
    --add-comments=Translators --sort-by-file --no-wrap \
    --files-from=po/POTFILES --output=po/presence.pot
for lang in $(cat po/LINGUAS); do
    msgmerge --quiet --update --backup=none --no-wrap "po/$lang.po" po/presence.pot
done
