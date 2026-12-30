"""
i18n_scan.py — Find the interface text in the window's code that is not marked
for translation.

Used by test_translatable.py.  A string counts as interface text when it is
handed to something that shows it to a person: a title, label, tooltip,
subtitle, description, heading, body, placeholder, an alert's response, a menu
item, a toast or an error.  It counts as marked when it is the argument of
``_()`` or ``ngettext()``, or is built from one with ``.format()``.
A line that ends ``# untranslated`` holds text that is the same in every
language, such as a CSS value for a person to type.

Only the GTK frontend is scanned.  ``slides/`` and ``model/`` write English,
which the CLI prints; what they have to tell a person is a ``Message``, which
the window translates (slides/message.py).
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "src" / "presence"

#: Keyword arguments that carry interface text.
TEXT_KEYWORDS = {
    "title", "subtitle", "label", "tooltip_text", "heading", "body",
    "description", "placeholder_text", "accessible_name", "button_label",
    "accept_label", "message", "button", "comments",
}

#: Methods whose first argument is interface text.
TEXT_SETTERS = {
    "set_title", "set_subtitle", "set_tooltip_text", "set_label",
    "set_heading", "set_body", "set_description", "set_placeholder_text",
    "set_button_label", "set_accept_label", "show_toast", "show_error",
    "new_with_label", "new_with_mnemonic", "set_tooltip_markup",
    "set_markup", "add_titled", "set_suffix", "set_prefix", "set_text",
    # Presence's own: a toast or an error in the theme editor, a file
    # chooser's filter.
    "_toast", "_show_error", "make_file_filter", "show_banner",
}

#: Methods and the index of the argument that is interface text.
TEXT_POSITIONS = {
    "add_response": 1,          # Adw.AlertDialog: (id, label)
    "append": 0,                # Gio.Menu: (label, action)
    "append_submenu": 0,
    "append_section": 0,
    "insert": 1,                # Gio.Menu: (position, label, action)
    "add_titled": 2,            # Gtk.Stack: (child, name, title)
    "set_response_label": 1,
    "show_banner": 1,           # DiskWatch: (title, button)
}

#: Calls whose argument is interface text by construction.
TEXT_CONSTRUCTORS = {"Toast", "Label", "WindowTitle", "StatusPage"}

MARKERS = {"_", "ngettext", "C_", "pgettext"}

#: Files that show nothing to a person.
SKIP = {"__init__.py", "__main__.py", "app_id.py", "app_logging.py",
        "i18n.py", "motion.py", "memory.py"}


@dataclass(frozen=True)
class Unmarked:
    path: Path
    line: int
    text: str

    def __str__(self) -> str:
        return f"{self.path.relative_to(ROOT)}:{self.line}  {self.text!r}"


def _name(func: ast.expr) -> str | None:
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


def _is_marked(node: ast.expr) -> bool:
    if isinstance(node, ast.Call):
        name = _name(node.func)
        if name in MARKERS:
            return True
        # _("… {n} …").format(n=…)
        if name == "format" and isinstance(node.func, ast.Attribute):
            return _is_marked(node.func.value)
    return False


def _has_words(text: str) -> bool:
    """A string a person reads: it has a letter, and is not an identifier."""
    if not any(c.isalpha() for c in text):
        return False
    stripped = text.strip()
    if stripped.startswith("<"):
        return False                # XML or markup being put together
    # Action names, icon names, CSS classes, ids: no spaces, has - . : _ only.
    # Tested on the text as written: "Error: " has a space, "win.open" none.
    if not any(c.isspace() for c in text) and any(c in text for c in "-.:_/"):
        return False
    return True


def _text_of(node: ast.expr) -> str | None:
    """The literal text *node* shows, or None when it is not literal text."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        parts = [v.value for v in node.values
                 if isinstance(v, ast.Constant) and isinstance(v.value, str)]
        return "{…}".join(parts) if parts else None
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mod)):
        left = _text_of(node.left)
        if left is not None:
            return left
        return _text_of(node.right)
    if isinstance(node, ast.IfExp):
        return _text_of(node.body) or _text_of(node.orelse)
    if isinstance(node, (ast.List, ast.Tuple)):
        for elt in node.elts:
            t = _text_of(elt)
            if t is not None:
                return t
    return None


def _candidates(call: ast.Call):
    name = _name(call.func)
    for kw in call.keywords:
        if kw.arg in TEXT_KEYWORDS:
            yield kw.value
    if name in TEXT_SETTERS and call.args:
        yield call.args[0]
    if name in TEXT_POSITIONS and len(call.args) > TEXT_POSITIONS[name]:
        yield call.args[TEXT_POSITIONS[name]]
    if name in TEXT_CONSTRUCTORS and call.args:
        yield call.args[0]
    if (name == "emit" and len(call.args) >= 2
            and isinstance(call.args[0], ast.Constant)
            and call.args[0].value == "notify-user"):
        yield call.args[1]          # the editor's message for the window
    if name == "_show_error" and len(call.args) >= 2:
        yield call.args[1]
    if name == "update_property" and len(call.args) == 2:
        # update_property([Gtk.AccessibleProperty.LABEL], ["Open"])
        yield call.args[1]


def _spoken_names(function: ast.AST) -> set[str]:
    """The local names a function shows to a person, or returns as text."""
    names = set()
    for node in ast.walk(function):
        shown = []
        if isinstance(node, ast.Call):
            shown = list(_candidates(node))
        elif isinstance(node, ast.Return) and node.value is not None:
            shown = [node.value]
        for value in shown:
            names |= {n.id for n in ast.walk(value) if isinstance(n, ast.Name)}
    return names


def _said_in_steps(function: ast.AST):
    """
    Sentences put together before they are shown.

    ``said = f"{time} ahead"`` a few lines above ``set_text(said)`` is
    interface text as much as if it were written in the call, and so is an
    f-string that a method returns for another module to show.
    """
    names = _spoken_names(function)
    for node in ast.walk(function):
        if isinstance(node, (ast.Assign, ast.AugAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if any(isinstance(t, ast.Name) and t.id in names for t in targets):
                yield node.value
        elif isinstance(node, ast.Return) and node.value is not None:
            yield node.value


def _is_sentence(text: str) -> bool:
    """Words with a space between or beside them: not a name or a CSS value."""
    return (re.search(r"(^|\s|})[A-Za-z]{2,}", text) is not None
            and any(c.isspace() for c in text)
            and not re.search(r"[{;]\s*[\w-]+:|^\s*[.#\[!`*>-]|</?\w", text))


def _sentences_in(tree: ast.AST):
    """Every f-string or literal sentence that reaches a person in steps."""
    for function in ast.walk(tree):
        if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        returns_text = (isinstance(function.returns, ast.Name)
                        and function.returns.id == "str")
        for value in _said_in_steps(function):
            choices = [value.body, value.orelse] if isinstance(value, ast.IfExp) else [value]
            for one in choices:
                if _is_marked(one) or not isinstance(one, (ast.Constant, ast.JoinedStr)):
                    continue
                text = _text_of(one)
                if text and _is_sentence(text) and (returns_text or _shown(function)):
                    yield one, text


def _shown(function: ast.AST) -> bool:
    return any(True for node in ast.walk(function) if isinstance(node, ast.Call)
               for _value in _candidates(node))


def unmarked_in(path: Path) -> list[Unmarked]:
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source, str(path))
    lines = source.splitlines()
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        for value in _candidates(node):
            items = value.elts if isinstance(value, (ast.List, ast.Tuple)) else [value]
            for item in items:
                if isinstance(item, ast.IfExp):
                    items_ = [item.body, item.orelse]
                else:
                    items_ = [item]
                for one in items_:
                    if _is_marked(one):
                        continue
                    text = _text_of(one)
                    # "# untranslated" on the line: text that is the same
                    # in every language, like a CSS value to type.
                    if "# untranslated" in lines[one.lineno - 1]:
                        continue
                    if text is not None and _has_words(text):
                        found.append(Unmarked(path, one.lineno, text))
    seen = {u.line for u in found}
    for node, text in _sentences_in(tree):
        if node.lineno not in seen and "# untranslated" not in lines[node.lineno - 1]:
            seen.add(node.lineno)
            found.append(Unmarked(path, node.lineno, text))
    return found


#: A property of a Blueprint file set to a plain string, not to _("…").
_BLP_PLAIN = re.compile(r"""^\s*([a-z-]+)\s*:\s*(["'])(.*)\2\s*;""")


def unmarked_in_blueprint(path: Path) -> list[Unmarked]:
    """The same question for a ``.blp`` file, whose properties use dashes."""
    keywords = {k.replace("_", "-") for k in TEXT_KEYWORDS}
    found = []
    lines = path.read_text(encoding="utf-8").splitlines()
    for number, line in enumerate(lines, 1):
        match = _BLP_PLAIN.match(line)
        if (match and match[1] in keywords and _has_words(match[3])
                and "// untranslated" not in line):
            found.append(Unmarked(path, number, match[3]))
    return found


def blueprint_files() -> list[Path]:
    return sorted((FRONTEND / "ui").glob("*.blp"))


def frontend_files() -> list[Path]:
    """Every module of the window: all but the two libraries under it."""
    return sorted(
        p for p in FRONTEND.rglob("*.py")
        if p.name not in SKIP
        and p.relative_to(FRONTEND).parts[0] not in ("slides", "model"))


def library_files() -> list[Path]:
    """The two libraries, but for the module that makes messages."""
    return sorted(p for folder in ("slides", "model")
                  for p in (FRONTEND / folder).rglob("*.py")
                  if p.name != "message.py")


def all_unmarked() -> list[Unmarked]:
    out: list[Unmarked] = []
    for path in frontend_files():
        out.extend(unmarked_in(path))
    for path in blueprint_files():
        out.extend(unmarked_in_blueprint(path))
    return out


if __name__ == "__main__":
    for u in all_unmarked():
        print(u)
