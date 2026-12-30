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
so the command line and the window say exactly the same thing. Each is a
``Message`` (message.py): the command line prints it, and the window looks up
the same sentence in the writer's language.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import PurePath
from typing import TYPE_CHECKING

from . import limits
from .message import Counted, Joined, Message
from .utils import PICTURE_NAMES

if TYPE_CHECKING:
    from .frontmatter import SettingsProblem


def _join(names: Sequence[str], limit: int = 4) -> str:
    """
    ``a, b, c and 2 more`` — enough to go and look, not a wall of text.

    The command line prints these sentences one after the other, and a list of
    every offending slide would push the ones before it out of sight.
    """
    if len(names) > limit:
        more = len(names) - limit
        return Counted("{names} and {count} more", "{names} and {count} more",
                       more, names=Joined(", ", names[:limit]), count=more)
    if len(names) > 1:
        return Message("{names} and {last}",
                       names=Joined(", ", names[:-1]), last=names[-1])
    return names[0] if names else ""


def _on_slide(name: str, index: int) -> Message:
    """*name*, and the slide to look for it on."""
    return Message("{name} (slide {number})", name=name, number=index + 1)


def _sentences(parts: Sequence[str]) -> str | None:
    """*parts* one after the other, or None without any."""
    return Joined(" ", parts) if len(parts) > 1 else parts[0] if parts else None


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
    return Counted("Slide {slides} has more text than fits — the rest is clipped.",
                   "Slides {slides} have more text than fits — the rest is clipped.",
                   len(over), slides=_join([str(i + 1) for i in over]))


def missing_image_warning(slide_info: list[dict]) -> str | None:
    """One sentence naming the pictures that could not be found, if any."""
    missing = [_on_slide(src, i)
               for i, info in enumerate(slide_info)
               for src in info.get("missing_images") or ()]
    if not missing:
        return None
    return Counted("Picture not found: {names}.",
                   "{count} pictures not found: {names}.",
                   len(missing), count=len(missing), names=_join(missing))


def _where(slide_info: list[dict], key: str) -> list[str]:
    """Every address under *key*, each followed by the slide it is on."""
    return [_on_slide(_named(src), i)
            for i, info in enumerate(slide_info)
            for src in info.get(key) or ()]


def _named(src: str) -> str:
    """*src* as it can be said in a sentence."""
    return Message("one written into the text") if src.startswith("data:") else src


def blocked_image_warning(slide_info: list[dict]) -> str | None:
    """
    What to say about the pictures the deck was not allowed to load, if any.

    A deck may read files from its own folder, and the web only when it asks
    to and somebody allowed it (see sources.py).  A picture outside those
    places is left off the slide, so the writer has to be told why, and what
    to do about it.
    """
    # Just the file's name: the slide number says where to look.
    outside = [_on_slide(PurePath(src).name, i)
               for i, info in enumerate(slide_info)
               for src in info.get("outside_images") or ()]
    remote  = _where(slide_info, "remote_images")
    asked   = _where(slide_info, "not_allowed_images")
    network = _where(slide_info, "network_images")
    parts = []
    if outside:
        parts.append(Message(
            "Not loaded because it is outside the presentation's folder: "
            "{names}. Move it into the folder to use it.",
            names=_join(outside)))
    if remote:
        parts.append(Message(
            "Web picture not loaded: {names}. Add "
            "\"remote_images: true\" to the frontmatter to allow it.",
            names=_join(remote)))
    if asked:
        parts.append(Message(
            "Web picture not loaded, because it was not allowed: "
            "{names}. The window asks when it opens the presentation; "
            "presence-cli has --remote-images.",
            names=_join(asked)))
    if network:
        parts.append(Message(
            "Web picture not loaded: {names}. An address on this "
            "computer or its own network is never used.",
            names=_join(network)))
    return _sentences(parts)


def large_image_warning(slide_info: list[dict]) -> str | None:
    """One sentence naming the pictures with too many pixels, if any."""
    large = _where(slide_info, "large_images")
    if not large:
        return None
    return Counted(
        "Picture too large to use: {names}. The most is {pixels} million "
        "pixels, and {size} from the web.",
        "Pictures too large to use: {names}. The most is {pixels} million "
        "pixels, and {size} from the web.",
        len(large), names=_join(large),
        pixels=limits.PICTURE_PIXELS // 1_000_000,
        size=limits.megabytes(limits.WEB_PICTURE_BYTES))


def unloaded_image_warning(slide_info: list[dict]) -> str | None:
    """One sentence naming the pictures that could not be fetched, if any."""
    unloaded = _where(slide_info, "unloaded_images")
    if not unloaded:
        return None
    return Counted("Picture could not be loaded: {names}.",
                   "Pictures could not be loaded: {names}.",
                   len(unloaded), names=_join(unloaded))


def web_limit_warning(slide_info: list[dict]) -> str | None:
    """What to say about web pictures that took too long, or were too many."""
    slow = _where(slide_info, "slow_images")
    excess = _where(slide_info, "excess_images")
    parts = []
    if slow:
        parts.append(Message(
            "Web picture not loaded, because its site is too slow: "
            "{names}. Try again later, or save the picture beside the "
            "presentation.", names=_join(slow)))
    if excess:
        parts.append(Message(
            "Web picture not loaded: {names}. A presentation may "
            "load {size} from the web, in {minutes} minutes at most.",
            names=_join(excess), size=limits.megabytes(limits.WEB_ALL_BYTES),
            minutes=round(limits.WEB_ALL_SECONDS / 60)))
    return _sentences(parts)


def damaged_image_warning(slide_info: list[dict]) -> str | None:
    """One sentence naming the files that are not a whole picture, if any."""
    damaged = _where(slide_info, "damaged_images")
    if not damaged:
        return None
    return Counted("Picture is damaged, or not a picture: {names}.",
                   "Pictures are damaged, or not pictures: {names}.",
                   len(damaged), names=_join(damaged))


def background_warning(slide_info: list[dict]) -> str | None:
    """
    One sentence naming the slides whose ``background:`` is not a colour.

    The slide keeps the theme's background, which looks deliberate, so the
    typo has to be said out loud.
    """
    bad = [_on_slide(info["bad_background"], i)
           for i, info in enumerate(slide_info) if info.get("bad_background")]
    if not bad:
        return None
    return Counted("Background is not a colour, so the slide keeps its "
                   "theme's: {names}.",
                   "Backgrounds are not colours, so those slides keep their "
                   "theme's: {names}.",
                   len(bad), names=_join(bad))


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
    if any(info.get("skipped_sections") for info in slide_info):
        return Counted("The agenda on slide {slides} is empty: every section "
                       "is skipped.",
                       "The agenda on slides {slides} is empty: every section "
                       "is skipped.",
                       len(empty), slides=_join([str(n) for n in empty]))
    return Counted("The agenda on slide {slides} is empty: no slide after the "
                   "cover starts with a single # heading.",
                   "The agenda on slides {slides} is empty: no slide after the "
                   "cover starts with a single # heading.",
                   len(empty), slides=_join([str(n) for n in empty]))


def skip_warning(slide_info: list[dict]) -> str | None:
    """
    One sentence naming the slides that ask to skip a section they do not start.

    Nothing is skipped then, so the room would see what the writer meant to
    leave out.
    """
    lost = [str(i + 1) for i, info in enumerate(slide_info)
            if info.get("no_section_to_skip")]
    if not lost:
        return None
    return Counted("Slide {slides} asks to skip its section, but no section "
                   "starts there. One starts at a slide after the cover whose "
                   "first heading has a single #.",
                   "Slides {slides} ask to skip their section, but no section "
                   "starts there. One starts at a slide after the cover whose "
                   "first heading has a single #.",
                   len(lost), slides=_join(lost))


# ── The deck's settings ───────────────────────────────────────────────────────

def settings_warning(problem: SettingsProblem | None) -> str | None:
    """
    One sentence when the settings block could not be read, if it could not.

    The block is then a slide, and the deck comes back without its theme.
    """
    if problem is None:
        return None
    said = Message("The settings at the top cannot be read, because of line "
                   "{number} ({text}).",
                   number=problem.line, text=_shorten(problem.text, 60))
    return _sentences([said, problem.hint] if problem.hint else [said])


def theme_warning(name: str, used: str) -> str:
    return Message("Theme '{name}' is not installed — using {used}.",
                   name=name, used=used)


def ratio_warning(ratio: str, used: str, known: Sequence[str]) -> str:
    return Message("Ratio '{ratio}' is not one of {names} or {last} — using "
                   "{used}.", ratio=ratio, names=", ".join(known[:-1]),
                   last=known[-1], used=used)


def logo_warning(name: str, in_folder: bool) -> str:
    """*in_folder*: the deck names it, so it has to be in the deck's folder."""
    size = limits.megabytes(limits.LOGO_BYTES)
    if in_folder:
        return Message("Logo not shown: {name}. It has to be a {types} file in "
                       "the presentation's folder, of {size} at most.",
                       name=name, types=PICTURE_NAMES, size=size)
    return Message("Logo not shown: {name}. It has to be a {types} file, of "
                   "{size} at most.", name=name, types=PICTURE_NAMES, size=size)


def stylesheet_warning(name: str) -> str:
    return Message("Stylesheet not used: {name}. It has to be a CSS file in "
                   "the presentation's folder.", name=name)


def encoding_warning(name: str) -> str:
    """Said when a file is opened, since its letters may have been misread."""
    return Message("{name} is not stored as Unicode, so it was read as Western "
                   "European text. Check its accented letters.", name=name)


#: Each looks through the slides for one kind of problem.
def chart_warning(slide_info: list[dict]) -> str | None:
    """One sentence for each table that asks to be a chart and is not one."""
    return _sentences([
        Message("The chart on slide {number} could not be drawn: {reason}.",
                number=i + 1, reason=reason)
        for i, info in enumerate(slide_info)
        for reason in info.get("chart_problems") or ()])



def link_warning(slide_info: list[dict]) -> str | None:
    """One sentence for each link that goes nowhere outside this computer."""
    return _sentences([
        Message("The link to “{address}” on slide {number} was left out, "
                "because it is not an internet address. If it is one, start "
                "it with https://.", address=address, number=i + 1)
        for i, info in enumerate(slide_info)
        for address in info.get("lost_links") or ()])


_ABOUT_SLIDES = (overflow_warning, missing_image_warning, blocked_image_warning,
                 large_image_warning, unloaded_image_warning,
                 web_limit_warning, damaged_image_warning, background_warning,
                 agenda_warning, skip_warning, chart_warning, link_warning)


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
        return Message("The build ran out of memory. Try smaller pictures, or "
                       "split the deck into more than one file.")
    if isinstance(exc, OSError) and (exc.filename or exc.strerror):
        name = PurePath(str(exc.filename)).name if exc.filename else ""
        reason = exc.strerror or str(exc)
        if isinstance(exc, FileNotFoundError):
            return (Message("{name} was not found.", name=name) if name else
                    Message("A file was not found: {reason}.", reason=reason))
        if isinstance(exc, PermissionError):
            return (Message("Presence is not allowed to write {name}.", name=name)
                    if name else
                    Message("Permission denied: {reason}.", reason=reason))
        return (Message("Could not use {name}: {reason}.", name=name,
                        reason=reason) if name else f"{reason}.")
    if exc.args and isinstance(exc.args[0], Message):
        return exc.args[0]
    text = _first_line(exc)
    if isinstance(exc, (ValueError, ImportError)) and text:
        return text if text.endswith((".", "?", "!")) else text + "."
    kind = type(exc).__name__
    return (Message("The build failed with {kind}: {text}", kind=kind, text=text)
            if text else Message("The build failed with {kind}.", kind=kind))


def _first_line(exc: BaseException) -> str:
    text = str(exc).strip().splitlines()
    return _shorten(text[0].strip() if text else "", _FIRST_LINE_LIMIT)


def _shorten(line: str, limit: int) -> str:
    return line if len(line) <= limit else line[:limit - 1].rstrip() + "…"
