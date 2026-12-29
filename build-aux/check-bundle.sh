#!/bin/sh
# Fail unless a Presence.flatpak bundle carries every translation in
# po/LINGUAS, the compiled interface and every city theme.
#
#   check-bundle.sh BUNDLE
#
# flatpak-builder by default splits translations into a .Locale extension,
# which a bundle does not contain.  The manifest turns that off with
# "separate-locales": false; this checks the result.
set -eu
bundle=${1:?usage: check-bundle.sh BUNDLE}
top="$(dirname "$0")/.."
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
ostree init --mode=archive-z2 --repo="$work/repo"
flatpak build-import-bundle --no-update-summary "$work/repo" "$bundle"
ref=$(ostree refs --repo="$work/repo" | grep '^app/')
missing=0
for lang in $(cat "$top/po/LINGUAS"); do
    mo="/files/share/locale/$lang/LC_MESSAGES/presence.mo"
    if ostree ls --repo="$work/repo" "$ref" "$mo"; then :; else
        echo "missing from the bundle: $mo" >&2
        missing=1
    fi
done
if ! ostree ls -R --repo="$work/repo" "$ref" /files/lib | grep -q '/presence/presence\.gresource$'; then
    echo "missing from the bundle: presence.gresource, the compiled interface" >&2
    missing=1
fi
packed=$(ostree ls -R --repo="$work/repo" "$ref" /files/lib)
for theme in "$top"/src/presence/city_themes/*/; do
    theme=$(basename "$theme")
    if ! echo "$packed" | grep -q "/presence/city_themes/$theme/theme\.json$"; then
        echo "missing from the bundle: the theme $theme" >&2
        missing=1
    fi
done
exit "$missing"
