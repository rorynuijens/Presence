"""
app_logging.py — Where the window's log messages go.

main() calls configure_logging() once, before the application starts.
Every other module gets its logger the usual way:

    import logging
    log = logging.getLogger(__name__)
"""

import logging
import os
import sys


def configure_logging(debug: bool = False) -> None:
    """
    Send log messages to stderr: warnings and worse normally, everything
    when *debug* is true or the PRESENCE_DEBUG environment variable is set.
    """
    if os.environ.get("PRESENCE_DEBUG"):
        debug = True
    level = logging.DEBUG if debug else logging.WARNING

    handler = logging.StreamHandler(sys.stderr)
    handler.setLevel(level)
    handler.setFormatter(logging.Formatter(
        "%(levelname)s  %(name)s  %(message)s"
    ))

    root = logging.getLogger()
    root.setLevel(level)
    # A second call (from a test, say) must not print every message twice.
    if not root.handlers:
        root.addHandler(handler)
