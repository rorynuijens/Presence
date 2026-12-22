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

import sys

try:
    import yaml
    _YAML_AVAILABLE = True
except ImportError:
    _YAML_AVAILABLE = False
    print("Warning: pip install pyyaml  — frontmatter parsing disabled",
          file=sys.stderr)

import copy
import functools
import re

# YAML 1.1 (used by PyYAML's safe_load) treats bare colon-separated integers
# as sexagesimal numbers.  The formula is: each group × 60^position, summed
# left-to-right.  Two-part ratios with a single-digit second segment become
# integers:
#   16:9  →  16×60 + 9 = 969
#    4:3  →   4×60 + 3 = 243
# PyYAML does not apply sexagesimal parsing to "16:10" and keeps it as the
# string "16:10"; the integer 970 therefore never occurs and is absent below.
# We coerce every form — integer and string — to the canonical "W:H" string.
_RATIO_COERCE: dict = {
    # Integer keys — what yaml.safe_load produces for unquoted two-part ratios
    969: "16:9",   # 16×60 + 9
    243: "4:3",    # 4×60  + 3
    # String keys — pre-stringified or already-canonical variants
    "969":  "16:9",
    "243":  "4:3",
    "16:9":  "16:9",
    "4:3":   "4:3",
    "16:10": "16:10",
}

# Matches <!-- key: value --> anywhere in a slide
_DIRECTIVE_RE = re.compile(
    r'^\s*<!--\s*([\w-]+)\s*:\s*(.+?)\s*-->', re.MULTILINE
)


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
    meta = _read_yaml(yaml_block.strip())
    if not isinstance(meta, dict):
        return None
    return copy.deepcopy(meta), remaining


@functools.lru_cache(maxsize=32)
def _read_yaml(block: str):
    """
    What YAML makes of *block*, or None when it cannot read it.

    Remembered, because the editor reads the deck on every keystroke and
    the settings block at the top almost never changes.  Callers get a copy
    (see :func:`_load_block`), since the answer is a dict they may change.
    """
    try:
        return yaml.safe_load(block)
    except yaml.YAMLError:
        return None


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
    found anywhere in the slide.

    Currently recognised keys:
        theme   — "dark" or "light" (per-slide appearance override)
    """
    return {
        m.group(1).lower(): m.group(2).strip()
        for m in _DIRECTIVE_RE.finditer(slide_md)
    }


# The same comment, matched from its own line so that removing it cannot eat
# the blank lines above it.
_DIRECTIVE_LINE_RE = re.compile(
    r'^([ \t]*)<!--\s*[\w-]+\s*:\s*.+?-->[ \t]*', re.MULTILINE
)


def strip_slide_directives(slide_md: str) -> str:
    """
    *slide_md* without the directives, and with its line numbering intact.

    A directive is an instruction to the engine, not something the room is
    meant to read — but Markdown is rendered with raw HTML off, so an
    unremoved ``<!-- theme: dark -->`` reached the slide as that literal
    text.  Only the comment is taken, never the line, because every line
    number after it is a fold measurement and a reveal step boundary.
    """
    return _DIRECTIVE_LINE_RE.sub(r'\1', slide_md)


def _normalise(meta: dict) -> dict:
    if "ratio" in meta:
        raw = meta["ratio"]
        meta["ratio"] = _RATIO_COERCE.get(raw, str(raw))
    for key in ("theme", "logo", "custom_css"):
        if key in meta:
            meta[key] = str(meta[key])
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


def raw_frontmatter(text: str) -> str:
    """
    Return the raw frontmatter block (including delimiters) from *text*,
    or an empty string if no frontmatter is present.
    """
    span = frontmatter_span(text)
    if span is None:
        return ""
    return text[span[0]:span[1]]


@functools.lru_cache(maxsize=32)
def _key_line_re(key: str) -> "re.Pattern[str]":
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

