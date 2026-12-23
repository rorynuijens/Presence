#!/usr/bin/env python3
"""Print the version in pyproject.toml, which meson.build takes as its own."""

import tomllib
from pathlib import Path

PYPROJECT = Path(__file__).resolve().parent.parent / "pyproject.toml"

if __name__ == "__main__":
    print(tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"]["version"])
