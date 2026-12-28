"""
diagnostics.py — What a finished build has to tell the writer.

Some problems don't show on the slide itself. The slide just looks a bit
off, and nobody can tell why:

* the text runs past the bottom of the slide,
* a picture's file isn't there,
* a picture is somewhere the deck isn't allowed to read, or on the web,
* a picture is too large or damaged, or a web site didn't send it (in time),
* the theme, ratio, logo or stylesheet the deck names can't be used,
* the settings at the top can't be read.

So the build says each one in words. The sentences are written here, once,
so the command line and the window say exactly the same thing.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import PurePath
from typing import TYPE_CHECKING

from . import limits
from .utils import PICTURE_NAMES

if TYPE_CHECKING:
    from .frontmatter import SettingsProblem


def _join(names: list[str], limit: int = 4) -> str:
    """
    ``a, b, c and 2 more`` — enough to go and look, not a wall of text.

    The command line prints these sentences one after the other, and a list of
    every offending slide would push the ones before it out of sight.
    """
    if len(names) > limit:
        return ", ".join(names[:limit]) + f" and {len(names) - limit} more"
    if len(names) > 1:
        return ", ".join(names[:-1]) + f" and {names[-1]}"
    return names[0] if names else ""


def overflow_warning(slide_info: list[dict]) -> str | None:
    """
    One sentence naming the slides with more text than fits, if any.

    A slide counts as over when it was fragmented onto a second page — the
    content the build then drops — or when the fold found a block reaching
    into the padding the theme reserves for the slide number.  Both are the
    slide running out of room, and neither implies the other, so the sentence
    is built from the union rather than from whichever was measured first.
    """
    over = [i for i, info in enumerate(slide_info)
            if info.get("fold_line") is not None or info.get("clipped")]
    if not over:
        return None
    noun = "Slide" if len(over) == 1 else "Slides"
    verb = "has" if len(over) == 1 else "have"
    where = _join([str(i + 1) for i in over])
    return f"{noun} {where} {verb} more text than fits — the rest is clipped."


def missing_image_warning(slide_info: list[dict]) -> str | None:
    """One sentence naming the pictures that could not be found, if any."""
    missing = [f"{src} (slide {i + 1})"
               for i, info in enumerate(slide_info)
               for src in info.get("missing_images") or ()]
    if not missing:
        return None
    if len(missing) == 1:
        return f"Picture not found: {missing[0]}."
    return f"{len(missing)} pictures not found: {_join(missing)}."


def _where(slide_info: list[dict], key: str) -> list[str]:
    """Every address under *key*, each followed by the slide it is on."""
    return [f"{_named(src)} (slide {i + 1})"
            for i, info in enumerate(slide_info)
            for src in info.get(key) or ()]


def _named(src: str) -> str:
    """*src* as it can be said in a sentence."""
    return "one written into the text" if src.startswith("data:") else src


def _one(names: list[str]) -> str:
    return "Picture" if len(names) == 1 else "Pictures"


def blocked_image_warning(slide_info: list[dict]) -> str | None:
    """
    What to say about the pictures the deck was not allowed to load, if any.

    A deck may read files from its own folder, and the web only when it asks
    to and somebody allowed it (see sources.py).  A picture outside those
    places is left off the slide, so the writer has to be told why, and what
    to do about it.
    """
    # Just the file's name: the slide number says where to look.
    outside = [f"{PurePath(src).name} (slide {i + 1})"
               for i, info in enumerate(slide_info)
               for src in info.get("outside_images") or ()]
    remote  = _where(slide_info, "remote_images")
    asked   = _where(slide_info, "not_allowed_images")
    network = _where(slide_info, "network_images")
    parts = []
    if outside:
        parts.append(
            f"Not loaded because it is outside the presentation's folder: "
            f"{_join(outside)}. Move it into the folder to use it."
        )
    if remote:
        parts.append(
            f"Web picture not loaded: {_join(remote)}. Add "
            f"\"remote_images: true\" to the frontmatter to allow it."
        )
    if asked:
        parts.append(
            f"Web picture not loaded, because it was not allowed: "
            f"{_join(asked)}. The window asks when it opens the presentation; "
            f"presence-cli has --remote-images."
        )
    if network:
        parts.append(
            f"Web picture not loaded: {_join(network)}. An address on this "
            f"computer or its own network is never used."
        )
    return " ".join(parts) or None


def large_image_warning(slide_info: list[dict]) -> str | None:
    """One sentence naming the pictures with too many pixels, if any."""
    large = _where(slide_info, "large_images")
    if not large:
        return None
    return (f"{_one(large)} too large to use: {_join(large)}. The most is "
            f"{limits.PICTURE_PIXELS // 1_000_000} million pixels, and "
            f"{limits.megabytes(limits.WEB_PICTURE_BYTES)} from the web.")


def unloaded_image_warning(slide_info: list[dict]) -> str | None:
    """One sentence naming the pictures that could not be fetched, if any."""
    unloaded = _where(slide_info, "unloaded_images")
    if not unloaded:
        return None
    return f"{_one(unloaded)} could not be loaded: {_join(unloaded)}."


def web_limit_warning(slide_info: list[dict]) -> str | None:
    """What to say about web pictures that took too long, or were too many."""
    slow = _where(slide_info, "slow_images")
    excess = _where(slide_info, "excess_images")
    parts = []
    if slow:
        parts.append(
            f"Web picture not loaded, because its site is too slow: "
            f"{_join(slow)}. Try again later, or save the picture beside the "
            f"presentation.")
    if excess:
        parts.append(
            f"Web picture not loaded: {_join(excess)}. A presentation may "
            f"load {limits.megabytes(limits.WEB_ALL_BYTES)} from the web, in "
            f"{limits.WEB_ALL_SECONDS / 60:.0f} minutes at most.")
    return " ".join(parts) or None


def damaged_image_warning(slide_info: list[dict]) -> str | None:
    """One sentence naming the files that are not a whole picture, if any."""
    damaged = _where(slide_info, "damaged_images")
    if not damaged:
        return None
    if len(damaged) == 1:
        return f"Picture is damaged, or not a picture: {damaged[0]}."
    return f"Pictures are damaged, or not pictures: {_join(damaged)}."


def background_warning(slide_info: list[dict]) -> str | None:
    """
    One sentence naming the slides whose ``background:`` is not a colour.

    The slide keeps the theme's background, which looks deliberate, so the
    typo has to be said out loud.
    """
    bad = [f"{info['bad_background']} (slide {i + 1})"
           for i, info in enumerate(slide_info) if info.get("bad_background")]
    if not bad:
        return None
    if len(bad) == 1:
        return (f"Background is not a colour, so the slide keeps its "
                f"theme's: {bad[0]}.")
    return (f"Backgrounds are not colours, so those slides keep their "
            f"theme's: {_join(bad)}.")


def agenda_warning(slide_info: list[dict]) -> str | None:
    """
    One sentence when an agenda has nothing to list.

    The slide comes out with its heading and an empty space, which looks
    like a slide still being written, so the reason has to be said.
    """
    empty = [i + 1 for i, info in enumerate(slide_info)
             if info.get("empty_agenda")]
    if not empty:
        return None
    where = (f"slide {empty[0]}" if len(empty) == 1
             else "slides " + _join([str(n) for n in empty]))
    return (f"The agenda on {where} is empty: no slide after the cover "
            f"starts with a single # heading.")


# ── The deck's settings ───────────────────────────────────────────────────────

def settings_warning(problem: SettingsProblem | None) -> str | None:
    """
    One sentence when the settings block could not be read, if it could not.

    The block is then a slide, and the deck comes back without its theme.
    """
    if problem is None:
        return None
    said = (f"The settings at the top cannot be read, because of line "
            f"{problem.line} ({_shorten(problem.text, 60)}).")
    return f"{said} {problem.hint}".rstrip()


def theme_warning(name: str, used: str) -> str:
    return f"Theme '{name}' is not installed — using {used}."


def ratio_warning(ratio: str, used: str, known: Sequence[str]) -> str:
    choices = f"{', '.join(known[:-1])} or {known[-1]}"
    return f"Ratio '{ratio}' is not one of {choices} — using {used}."


def logo_warning(name: str, in_folder: bool) -> str:
    """*in_folder*: the deck names it, so it has to be in the deck's folder."""
    where = " in the presentation's folder" if in_folder else ""
    return (f"Logo not shown: {name}. It has to be a {PICTURE_NAMES} "
            f"file{where}, of {limits.megabytes(limits.LOGO_BYTES)} at most.")


def stylesheet_warning(name: str) -> str:
    return (f"Stylesheet not used: {name}. It has to be a CSS file in the "
            f"presentation's folder.")


def encoding_warning(name: str) -> str:
    """Said when a file is opened, since its letters may have been misread."""
    return (f"{name} is not stored as Unicode, so it was read as Western "
            f"European text. Check its accented letters.")


#: Each looks through the slides for one kind of problem.
_ABOUT_SLIDES = (overflow_warning, missing_image_warning, blocked_image_warning,
                 large_image_warning, unloaded_image_warning,
                 web_limit_warning, damaged_image_warning, background_warning,
                 agenda_warning)


def build_warnings(slide_info: list[dict],
                   setting_warnings: Sequence[str] = (),
                   problem: SettingsProblem | None = None) -> list[str]:
    """
    Everything worth saying about a build that otherwise succeeded.

    *setting_warnings* are what working out the theme, ratio, logo and
    stylesheet had to say, and *problem* is what is wrong with the block
    they are in (``Deck.settings_problem``).

    One sentence for each kind of problem, naming the slides that have it.
    """
    return [w for w in (settings_warning(problem), *setting_warnings,
                        *(look(slide_info) for look in _ABOUT_SLIDES)) if w]


@dataclass(frozen=True)
class Problem:
    """One thing to put right, and the slide it is on if it is on one."""
    text:  str
    slide: int | None = None


def build_problems(slide_info: list[dict],
                   setting_warnings: Sequence[str] = (),
                   problem: SettingsProblem | None = None) -> list[Problem]:
    """
    What :func:`build_warnings` says, a slide at a time and in slide order.

    The sentences are the same ones, each made for a deck in which only that
    slide has anything the matter.
    """
    found = [Problem(w) for w in build_warnings([], setting_warnings, problem)]
    for i, info in enumerate(slide_info):
        only_this = [{}] * i + [info]
        found += [Problem(w, i) for look in _ABOUT_SLIDES
                  if (w := look(only_this))]
    return found


# ── A build that did not finish ───────────────────────────────────────────────

_FIRST_LINE_LIMIT = 200


def describe_failure(exc: BaseException) -> str:
    """
    One sentence saying why a build stopped, from the exception itself.

    "Check your Markdown" would be wrong nearly every time: the renderer
    accepts any text, so a build stops because a file could not be written,
    a file was missing, memory ran out, or WeasyPrint itself raised.  The
    writer needs the one fact that lets them fix it.

    So: a file problem names the file and the operating system's reason;
    a message the library wrote for people (the ``ValueError`` and
    ``ImportError`` raised in ``convert.py``) is passed through as written;
    anything else names the error and its first line, since that is what a
    bug report needs, and the full traceback is in the log.
    """
    if isinstance(exc, MemoryError):
        return ("The build ran out of memory. Try smaller pictures, or "
                "split the deck into more than one file.")
    if isinstance(exc, OSError) and (exc.filename or exc.strerror):
        name = PurePath(str(exc.filename)).name if exc.filename else ""
        reason = exc.strerror or str(exc)
        if isinstance(exc, FileNotFoundError):
            return f"{name} was not found." if name else f"A file was not found: {reason}."
        if isinstance(exc, PermissionError):
            return (f"Presence is not allowed to write {name}."
                    if name else f"Permission denied: {reason}.")
        return f"Could not use {name}: {reason}." if name else f"{reason}."
    text = _first_line(exc)
    if isinstance(exc, (ValueError, ImportError)) and text:
        return text if text.endswith((".", "?", "!")) else text + "."
    kind = type(exc).__name__
    return f"The build failed with {kind}: {text}" if text else f"The build failed with {kind}."


def _first_line(exc: BaseException) -> str:
    text = str(exc).strip().splitlines()
    return _shorten(text[0].strip() if text else "", _FIRST_LINE_LIMIT)


def _shorten(line: str, limit: int) -> str:
    return line if len(line) <= limit else line[:limit - 1].rstrip() + "…"
