#!/bin/sh
# Fetch the Blueprint compiler the Flatpak manifest pins into DIR, so CI
# compiles the interface with the version that ships.  It runs from its own
# source:  BLUEPRINT_COMPILER="python3 DIR/blueprint-compiler.py"
set -eu
dir=${1:?usage: get-blueprint.sh DIR}
manifest="$(dirname "$0")/../io.github.rorynuijens.Presence.json"
set -- $(python3 - "$manifest" <<'PY'
import json, sys
modules = json.load(open(sys.argv[1]))["modules"]
source = next(m for m in modules if m["name"] == "blueprint-compiler")["sources"][0]
print(source["url"], source["tag"], source["commit"])
PY
)
git clone --quiet --depth 1 --branch "$2" "$1" "$dir" 2>/dev/null
[ "$(git -C "$dir" rev-parse HEAD)" = "$3" ] || {
    echo "$2 is no longer commit $3" >&2
    exit 1
}
