#!/bin/sh
# Compile src/presence/ui/*.blp into src/presence/presence.gresource, where
# the app looks for it (src/presence/resources.py).
#
#   compile-ui.sh               compile
#   compile-ui.sh --if-needed   only when something in ui/ is newer
#   compile-ui.sh --strict      also fail on a warning or on formatting
#
# $BLUEPRINT_COMPILER names the compiler to use, instead of the one on PATH.
# Where a tool is not installed, the GNOME SDK's own are used if that SDK is.
set -eu
sdk=org.gnome.Sdk//50
mode=${1:-}
cd "$(dirname "$0")/.."
ui=src/presence/ui
out=src/presence/presence.gresource

if [ "$mode" = --if-needed ] && [ -f "$out" ] \
        && [ -z "$(find "$ui" -newer "$out")" ]; then
    exit 0
fi

blueprint=${BLUEPRINT_COMPILER:-blueprint-compiler}
# Unquoted on purpose, here and below: it may be "python3 …/blueprint-compiler.py".
if ! $blueprint --version >/dev/null 2>&1 \
        || ! command -v glib-compile-resources >/dev/null; then
    if [ -z "${PRESENCE_IN_SDK:-}" ] && command -v flatpak >/dev/null \
            && flatpak info "$sdk" >/dev/null 2>&1; then
        exec flatpak run --command=sh --filesystem="$PWD" --cwd="$PWD" \
            --env=PRESENCE_IN_SDK=1 --unset-env=BLUEPRINT_COMPILER \
            "$sdk" build-aux/compile-ui.sh $mode
    fi
    echo "compile-ui.sh needs blueprint-compiler and glib-compile-resources" \
         "(Fedora: blueprint-compiler glib2-devel; Debian: blueprint-compiler" \
         "libglib2.0-dev-bin)" >&2
    exit 1
fi

# Beside the output, so that the last step is a rename: another process may
# be reading the old file, or compiling as well.
work=$(mktemp -d src/presence/.ui-XXXXXX)
trap 'rm -rf "$work"' EXIT

$blueprint batch-compile "$work" "$ui" "$ui"/*.blp >"$work/log" 2>&1 || {
    cat "$work/log" >&2
    exit 1
}
if [ "$mode" = --strict ]; then
    # Gtk.ShortcutsWindow and its parts are deprecated.  Their replacement,
    # Adw.ShortcutsDialog, looks different, so moving to it is a change of
    # its own (docs/decisions/0020-blueprint.md).
    warnings=$(sed 's/\x1b\[[0-9;]*m//g' "$work/log" \
        | grep --no-group-separator -A1 -E '^(warning|upgrade): ' \
        | sed -E '/^warning: Gtk\.Shortcuts(Window|Section|Group|Shortcut) is deprecated$/,+1d')
    if [ -n "$warnings" ]; then
        printf '%s\n' "$warnings" >&2
        exit 1
    fi
    $blueprint format "$ui"/*.blp
fi
glib-compile-resources --sourcedir="$work" --target="$work/out" \
    "$ui/presence.gresource.xml"
mv "$work/out" "$out"
echo "Compiled $out with Blueprint $($blueprint --version)"
