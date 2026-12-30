"""
frontmatter.py — Parse YAML frontmatter and per-slide directives.

Frontmatter block (top of file):
    ---
    title: My Presentation
    theme: berlin
    ratio: "16:9"
    logo: assets/logo.png
    custom_css: my-overrides.css
    ---

Per-slide directives (first line of a slide block as an HTML comment):
    <!-- theme: dark -->

extract_slide_directives() is called by html.py for each slide before rendering.
"""

from __future__ import annotations

import copy
import functools
import re
import sys
from dataclasses import dataclass
from typing import Any

from .message import Message
from .syntax import cut, directives

try:
    import yaml
    from yaml.composer import ComposerError
    _YAML_AVAILABLE = True
except ImportError:
    _YAML_AVAILABLE = False
    print("Warning: pip install pyyaml  — frontmatter parsing disabled",
          file=sys.stderr)


@dataclass(frozen=True)
class SettingsProblem:
    """Why a settings block could not be read, for the writer to look at."""
    line: int           #: in the document, counted from 1
    text: str           #: what that line says
    hint: str = ""      #: what to do about it, when that is known


if _YAML_AVAILABLE:
    #: How deep lists and settings may nest.  Real ones nest once or twice.
    _MAX_DEPTH = 20

    class _SettingsLoader(yaml.SafeLoader):
        """
        YAML as a settings block needs it.

        Only ``true``, ``no`` and an empty value mean something other than
        what was typed.  Numbers, dates and times stay text: YAML would make
        969 of ``16:9``, drop the last digit of ``1.10``, and stop at
        ``2026-02-30``, a date that does not exist.

        A deck may come from anyone, so nesting has a limit, and a reference
        may repeat a word but not a list: lists of references to lists grow
        tenfold with every line.
        """

        _depth = 0

        def compose_node(self, parent, index):
            repeats = self.check_event(yaml.AliasEvent)
            if self._depth >= _MAX_DEPTH:
                raise ComposerError(
                    None, None, "nested too deeply", self.peek_event().start_mark)
            self._depth += 1
            try:
                mark = self.peek_event().start_mark
                node = super().compose_node(parent, index)
            finally:
                self._depth -= 1
            if repeats and not isinstance(node, yaml.ScalarNode):
                raise ComposerError(
                    None, None, "a reference to a list or a group", mark)
            return node

    _TAG = "tag:yaml.org,2002:"
    _SettingsLoader.yaml_implicit_resolvers = {
        first: [(tag, pattern) for tag, pattern in known
                if tag in (_TAG + "bool", _TAG + "null", _TAG + "merge")]
        for first, known in yaml.SafeLoader.yaml_implicit_resolvers.items()
    }


def _find_frontmatter_block(text: str) -> tuple[str, str] | None:
    """
    Locate the YAML frontmatter block in *text*.

    Returns (yaml_block, remaining_markdown) where yaml_block is the raw
    content between the --- delimiters (not stripped).  Returns None if no
    valid block is found at the start of *text*.
    """
    stripped = text.lstrip()
    if not stripped.startswith("---"):
        return None
    rest = stripped[3:]
    end  = rest.find("\n---")
    if end == -1:
        return None
    return rest[:end], rest[end + 4:].lstrip("\n")


def _load_block(text: str) -> tuple[dict, str] | None:
    """
    The frontmatter at the top of *text*, as (meta, remaining), or None.

    A block only counts as frontmatter when YAML reads it as a set of
    ``key: value`` pairs.  A deck can open with ``---`` for other reasons,
    such as a slide that starts with a heading, and that slide has to stay
    a slide.  So a block that YAML reads as a word, a list, a number, only
    a comment, or cannot read at all, is left in the text untouched.
    """
    if not _YAML_AVAILABLE:
        return None
    block = _find_frontmatter_block(text)
    if block is None:
        return None
    yaml_block, remaining = block
    meta, _error = _read_yaml(yaml_block.strip())
    if not isinstance(meta, dict):
        return None
    return copy.deepcopy(meta), remaining


@functools.lru_cache(maxsize=32)
def _read_yaml(block: str) -> tuple[Any, Exception | None]:
    """
    What YAML makes of *block*, or None and the reason it cannot read it.

    Remembered, because the editor reads the deck on every keystroke and
    the settings block at the top almost never changes.  Callers get a copy
    (see :func:`_load_block`), since the answer is a dict they may change.
    """
    try:
        return yaml.load(block, Loader=_SettingsLoader), None
    except (yaml.YAMLError, ValueError, TypeError, LookupError,
            AttributeError) as exc:
        # The last four are how PyYAML answers a value that does not fit the
        # type a tag such as ``!!int`` gives it.
        return None, exc


#: The first line of a block that was meant as settings: ``key:``.
_KEY_RE = re.compile(r"[A-Za-z_][\w-]*[ \t]*:(?:[ \t]|$)")


def settings_problem(text: str) -> SettingsProblem | None:
    """
    What is wrong with the settings block at the top of *text*, if anything.

    Such a block stays in the deck as a slide, and none of its settings
    count.  Only a block that opens with a ``key:`` was meant as settings; a
    slide between two dividers has no problem.
    """
    if not _YAML_AVAILABLE:
        return None
    found = _find_frontmatter_block(text)
    if found is None:
        return None
    block = found[0].strip()
    written = [line for line in block.splitlines()
               if line.strip() and not line.lstrip().startswith("#")]
    if not written or not _KEY_RE.match(written[0]):
        return None
    _meta, error = _read_yaml(block)
    if error is None:
        return None

    lines = block.split("\n")
    index = min(_line_of(error), len(lines) - 1)
    line = lines[index]
    hint = ""
    if re.search(r":\s.*:(\s|$)", line):
        hint = Message("Put quotes around a value that has a colon in it.")
    elif re.match(r" *\t", line):
        hint = Message("Use spaces instead of a tab.")
    before = text[:text.index(block, text.index("---") + 3)].count("\n")
    return SettingsProblem(before + index + 1, line.strip(), hint)


def _line_of(error: Exception) -> int:
    """
    The line of the block *error* is about, counted from 0.

    For a quote or a bracket that is never closed, and a line without a
    colon, YAML notices only further down; it then also says where that
    began, which is the line to look at.
    """
    context = getattr(error, "context", None) or ""
    began = getattr(error, "context_mark", None)
    noticed = getattr(error, "problem_mark", None)
    mark = noticed or began
    if began is not None and ("scanning" in context or "flow" in context):
        mark = began
    return mark.line if mark is not None else 0


def parse_frontmatter(text: str) -> tuple[dict, str]:
    """
    Split *text* into its frontmatter and the Markdown after it.

    Returns (meta_dict, remaining_markdown).  When the top of *text* is not
    frontmatter (see :func:`_load_block`), or PyYAML is missing, the answer
    is ({}, text): no settings, and every word still in the deck.
    """
    loaded = _load_block(text)
    if loaded is None:
        return {}, text
    meta, remaining = loaded
    return _normalise(meta), remaining


def extract_slide_directives(slide_md: str) -> dict[str, str]:
    """
    Extract HTML comment directives from a slide's Markdown.

    Returns a dict of { key: value } for every <!-- key: value --> comment
    that begins a line outside code.

    Currently recognised keys:
        theme   — "dark" or "light" (per-slide appearance override)
    """
    return {key: value for key, value, _start, _end in directives(slide_md)}


def strip_slide_directives(slide_md: str) -> str:
    """
    *slide_md* without the directives, and with its line numbering intact.

    A directive is an instruction to the engine, not something the room is
    meant to read — but Markdown is rendered with raw HTML off, so an
    unremoved ``<!-- theme: dark -->`` reached the slide as that literal
    text.  Only the comment is taken, never the line, because every line
    number after it is a fold measurement and a reveal step boundary.

    ``<!-- chart: … -->`` stays: it belongs to the table below it, so the
    renderer takes it (chart.py).
    """
    spans = []
    for key, _value, start, end in directives(slide_md):
        if key == "chart":
            continue
        while slide_md[end:end + 1] in (" ", "\t"):
            end += 1
        spans.append((start, end))
    return cut(slide_md, spans)


def _normalise(meta: dict) -> dict:
    """The settings that name something, as text; one left empty is ``""``."""
    for key in ("theme", "ratio", "logo", "custom_css"):
        if key in meta:
            value = meta[key]
            if isinstance(value, list):
                value = ", ".join(str(item) for item in value)
            meta[key] = "" if value is None else str(value)
    return meta


def frontmatter_span(text: str) -> tuple[int, int] | None:
    """
    Where the frontmatter block sits in *text*, as (start, end) offsets.

    The span runs from the opening ``---`` to the end of the closing one.
    Anything before it (blank lines, say) and after it is left out, so a
    rewrite can splice a new block in and keep every other byte as it was.
    Returns None when there is no block, using the same rules as
    :func:`parse_frontmatter`.
    """
    if _load_block(text) is None:
        return None
    start = len(text) - len(text.lstrip())
    end = text.find("\n---", start + 3) + len("\n---")
    return start, end


@functools.lru_cache(maxsize=32)
def _key_line_re(key: str) -> re.Pattern[str]:
    """
    The pattern for *key*'s line in a settings block, in three parts: up to
    the value, the value, and the spaces and line ending after it.  A deck
    has few keys, so each pattern is made once.
    """
    return re.compile(
        rf"^([ \t]*{re.escape(key)}[ \t]*:[ \t]*)([^\r\n]*?)([ \t]*\r?)$",
        re.MULTILINE,
    )


def set_frontmatter_value(text: str, key: str, value: str) -> str | None:
    """
    *text* with the frontmatter's *key* set to *value*, or None for no change.

    Only a key the block already has is changed; a document that does not
    pin it is left alone.  Only the value's own characters are replaced:
    the indent, the spacing, quotes around the value, trailing spaces and
    a Windows line ending all stay exactly as the writer had them.
    """
    span = frontmatter_span(text)
    if span is None:
        return None
    start, end = span
    block = text[start:end]

    m = _key_line_re(key).search(block)
    if m is None:
        return None
    old = m.group(2)
    quote = old[0] if len(old) >= 2 and old[0] == old[-1] and old[0] in "'\"" else ""
    if old.strip(quote) == value:
        return None

    new_block = block[:m.start(2)] + quote + value + quote + block[m.end(2):]
    return text[:start] + new_block + text[end:]


def set_frontmatter_string(text: str, key: str, wanted: str) -> str | None:
    """
    *text* with the frontmatter's *key* reading back as *wanted*, or None.

    set_frontmatter_value() replaces the value's characters and keeps the
    quotes around them, which is right for nearly every edit and wrong for a
    few: after a bare ``key:`` it writes ``key:dark``, which YAML does not read
    as a setting, so the whole block stops being frontmatter; and an empty
    value has to be quoted, because a bare ``key:`` is null.  This tries the
    value as given, then with a space before it, then quoted, and keeps the
    first that reads back as *wanted* with every other key still there.
    None when the key is not pinned, nothing changes, or no form works.
    """
    before = parse_frontmatter(text)[0]
    if key not in before or before.get(key) == wanted:
        return None
    for value in (wanted, f" {wanted}", f'"{wanted}"', f' "{wanted}"'):
        new_text = set_frontmatter_value(text, key, value)
        if new_text is None:
            continue
        after = parse_frontmatter(new_text)[0]
        if after.get(key) == wanted and after.keys() == before.keys():
            return new_text
    return None

