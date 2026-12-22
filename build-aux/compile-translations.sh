#!/bin/sh
# Compile po/<lang>.po into <localedir>/<lang>/LC_MESSAGES/presence.mo for
# every language in po/LINGUAS.  The Flatpak manifest runs it with
# /app/share/locale.  To try a translation from a checkout:
#
#   build-aux/compile-translations.sh _locale
#   PRESENCE_LOCALEDIR=_locale LANGUAGE=nl .venv/bin/python -m presence
set -eu
localedir=${1:?usage: compile-translations.sh LOCALEDIR}
top="$(dirname "$0")/.."
for lang in $(cat "$top/po/LINGUAS"); do
    mkdir -p "$localedir/$lang/LC_MESSAGES"
    msgfmt --check --output-file="$localedir/$lang/LC_MESSAGES/presence.mo" \
        "$top/po/$lang.po"
done
