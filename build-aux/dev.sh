#!/bin/sh
# Run the window from this checkout, compiling the interface first if it has
# changed:  build-aux/dev.sh [FILE…]
# $PYTHON names the interpreter; the default is the checkout's .venv.
set -eu
top="$(cd "$(dirname "$0")/.." && pwd)"
"$top/build-aux/compile-ui.sh" --if-needed
export PYTHONPATH="$top/src${PYTHONPATH:+:$PYTHONPATH}"
exec "${PYTHON:-$top/.venv/bin/python}" -m presence "$@"
