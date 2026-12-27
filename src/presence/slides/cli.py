"""
cli.py — Command-line interface and watch mode.
"""

from __future__ import annotations

import argparse
import os
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from .themes       import ASPECT_RATIOS
from .theme_install import ThemeExistsError, install_theme
from .theme_loader import load_all_themes, user_themes_dir
from .convert      import convert
from .diagnostics  import describe_failure
from .utils        import PICTURE_NAMES, timestamp
from .version      import app_version

if TYPE_CHECKING:                       # watchdog is optional
    from watchdog.observers.api import BaseObserver


def main() -> None:
    args = _parse_args()

    if args.list_themes:
        _list_themes(args)
        return

    if args.install_theme:
        _install_theme_cmd(args)
        return

    if not hasattr(args, "input") or args.input is None:
        sys.exit("Input file is required unless using --list-themes or "
                 "--install-theme")

    if not args.input.exists():
        sys.exit(f"Input file not found: {args.input}")

    # `presence-cli talk.md` is the documented invocation and has exactly one
    # sensible answer, so the output argument is optional and defaults beside
    # the document.
    if args.output is None:
        args.output = args.input.with_suffix(".pdf")

    out_parent = args.output.parent
    if not out_parent.exists():
        sys.exit(f"Output directory does not exist: {out_parent}")
    refusal = _not_to_be_replaced(args.input, args.output)
    if refusal:
        sys.exit(refusal)

    theme_dir = Path(args.theme_dir) if args.theme_dir else None

    if args.watch:
        _watch(args, theme_dir)
    else:
        print(f"Converting '{args.input}' → '{args.output}'"
              f"  [theme={args.theme or 'from the deck'}, "
              f"ratio={args.ratio or 'from the deck'}]")
        try:
            convert(args.input, args.output, args.theme, args.ratio,
                    args.logo, args.thumbnails, theme_dir=theme_dir,
                    remote_images=args.remote_images)
        except Exception as exc:
            sys.exit(describe_failure(exc))
        print("Done ✓")


def _not_to_be_replaced(deck: Path, output: Path) -> str | None:
    """
    Why the PDF of *deck* may not be written to *output*, or None if it may.

    Only a PDF is ever written over.  ``presence-cli *.md`` names a second
    deck as the output, and that deck would be gone.
    """
    try:
        if not output.is_file():        # new, or something like /dev/stdout
            return None
        if output.samefile(deck):
            return (f"The output is the input file itself: {output}. "
                    f"Nothing was written.")
        with output.open("rb") as file:
            start = file.read(1024)
    except OSError as exc:
        return f"Cannot use {output}: {exc.strerror or exc}"
    # A PDF may have a few other bytes before its first line.
    if start and b"%PDF-" not in start:
        return (f"The output exists and is not a PDF: {output}. "
                f"Nothing was written.")
    return None


# ── Argument parsing ──────────────────────────────────────────────────────────

def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Convert Markdown to a PDF slideshow.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    # Version flag
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {app_version()}",
    )
    parser.add_argument("input",  type=Path, nargs="?",
                        help="Input .md file")
    parser.add_argument("output", type=Path, nargs="?",
                        help="Output .pdf file "
                             "(default: the input file with a .pdf suffix)")
    parser.add_argument(
        "--theme", default=None,
        help="Theme slug (default: the deck's own, or light); "
             "overrides the frontmatter",
    )
    parser.add_argument(
        "--ratio", choices=list(ASPECT_RATIOS), default=None,
        help="Slide aspect ratio (default: the deck's own, or 16:9); "
             "overrides the frontmatter",
    )
    parser.add_argument(
        "--logo", type=Path, default=None,
        help=f"Path to logo image ({PICTURE_NAMES}) shown on every slide",
    )
    parser.add_argument(
        "--remote-images", action="store_true",
        help="Let a deck that says remote_images: true load pictures from "
             "the web",
    )
    parser.add_argument(
        "--thumbnails", action="store_true",
        help="Generate a _index.html thumbnail overview of all slides",
    )
    parser.add_argument(
        "--watch", action="store_true",
        help="Watch the input file and rebuild the PDF on every save",
    )
    parser.add_argument(
        "--theme-dir", metavar="DIR", default=None,
        help="Extra directory to search for theme packages",
    )
    parser.add_argument(
        "--list-themes", action="store_true",
        help="List all installed themes and exit",
    )
    parser.add_argument(
        "--install-theme", metavar="PATH", default=None,
        help="Install a theme from a directory or .zip file and exit",
    )
    parser.add_argument(
        "--replace", action="store_true",
        help="With --install-theme: replace an installed theme of the same name",
    )
    return parser.parse_args()


# ── Theme management commands ─────────────────────────────────────────────────

def _list_themes(args: argparse.Namespace) -> None:
    theme_dir = Path(args.theme_dir) if args.theme_dir else None
    themes    = load_all_themes(extra_dir=theme_dir)
    print(f"{'Slug':<20} {'Name':<20} {'Author':<20} Description")
    print("-" * 80)
    for slug, t in sorted(themes.items()):
        print(f"{slug:<20} {t.name:<20} {t.author:<20} {t.description}")
    print(f"\n{len(themes)} theme(s) installed.")
    print(f"User theme directory: {user_themes_dir()}")


def _install_theme_cmd(args: argparse.Namespace) -> None:
    source = Path(args.install_theme)
    if not source.exists():
        sys.exit(f"Theme source not found: {source}")
    try:
        t = install_theme(source, replace=args.replace)
        print(f"Installed theme '{t.name}' (slug: {t.slug})")
        print(f"  Author: {t.author}")
        # Where it went: a zip, a renamed folder or a replaced theme all land
        # somewhere other than the source's own name.
        print(f"  Location: {t.source_dir}")
    except ThemeExistsError as exc:
        sys.exit(f"{exc} Pass --replace to replace it.")
    except (ValueError, OSError) as exc:
        sys.exit(f"Failed to install theme: {exc}")


# ── Watch mode ────────────────────────────────────────────────────────────────

#: How long a file must be left alone before it counts as saved.
_QUIET_SECONDS = 0.3
_POLL_SECONDS  = 1.0


def _run_convert(args: argparse.Namespace, theme_dir: Path | None) -> None:
    try:
        print(f"\n[{timestamp()}] Converting '{args.input}' → '{args.output}'"
              f"  [theme={args.theme or 'from the deck'}, "
              f"ratio={args.ratio or 'from the deck'}]")
        convert(args.input, args.output, args.theme, args.ratio,
                args.logo, args.thumbnails, theme_dir=theme_dir,
                remote_images=args.remote_images)
        print("Done ✓")
    except Exception as exc:
        print(f"Error: {describe_failure(exc)}", file=sys.stderr)


def _watch(args: argparse.Namespace, theme_dir: Path | None) -> None:
    target = args.input.resolve()
    try:
        observer, wait = _watch_events(target)
        how = ""
    except ImportError:
        print("watchdog not installed — using polling "
              "(pip install watchdog for faster detection)")
        observer, wait = None, _watch_by_polling(target)
        how = f" (polling every {_POLL_SECONDS}s)"
    print(f"Watching '{target}' for changes{how} — press Ctrl-C to stop")
    try:
        _run_convert(args, theme_dir)
        while True:
            wait()
            if target.exists():     # else it is being replaced, or is gone
                _run_convert(args, theme_dir)
    except KeyboardInterrupt:
        print("\nWatch mode stopped.")
    finally:
        if observer is not None:
            observer.stop()
            observer.join()


def _watch_events(target: Path) -> tuple[BaseObserver, Callable[[], None]]:
    """
    Watch *target* with watchdog.

    Returns the observer, and a function that waits for the next save.  A
    save during a build is remembered, so the wait after it ends at once.
    """
    from watchdog.events import FileSystemEventHandler
    from watchdog.observers import Observer

    changed = threading.Event()

    class _Handler(FileSystemEventHandler):
        # Many editors write a new file and move it over the old one, so the
        # file can be created or arrive by a move, and never be "modified".
        def on_modified(self, event) -> None:
            self._note(event.src_path)

        def on_created(self, event) -> None:
            self._note(event.src_path)

        def on_moved(self, event) -> None:
            self._note(event.dest_path)

        def _note(self, path: str | bytes) -> None:
            if Path(os.fsdecode(path)) == target:
                changed.set()

    def wait() -> None:
        changed.wait()
        while changed.is_set():     # one save is often several events
            changed.clear()
            time.sleep(_QUIET_SECONDS)

    observer = Observer()
    observer.schedule(_Handler(), str(target.parent), recursive=False)
    observer.start()
    return observer, wait


def _watch_by_polling(target: Path) -> Callable[[], None]:
    """A function that waits for the next save of *target* by looking at it."""
    def stamp() -> tuple[int, int, int] | None:
        try:
            st = target.stat()
        except OSError:
            return None
        return st.st_mtime_ns, st.st_size, st.st_ino

    seen = stamp()

    def wait() -> None:
        nonlocal seen
        while (now := stamp()) is None or now == seen:
            time.sleep(_POLL_SECONDS)
        seen = now

    return wait
