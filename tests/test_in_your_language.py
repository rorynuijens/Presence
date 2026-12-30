"""
test_in_your_language.py — What a build has to say, in the writer's language (I61).

*  The library writes English, and the command line prints exactly that.
*  The window says the same thing in Dutch, names and numbers included.
*  Whatever the library raises for a person to read is a message, so that no
   Dutch sentence ends in an English one.
"""

import ast
import copy
import pickle
import string

import pytest

from presence.slides.diagnostics import (Problem, build_problems, build_warnings,
                                         describe_failure, encoding_warning,
                                         logo_warning, ratio_warning,
                                         theme_warning)
from presence.slides.frontmatter import settings_problem
from presence.slides.message import Counted, Joined, Message
from tests import i18n_scan as scan
from tests.test_translations import _run_in, compiled  # noqa: F401


def _plain(message) -> str:
    return message.put(lambda text: text, lambda one, many, n: one if n == 1 else many)


# ── A message ─────────────────────────────────────────────────────────────────

def test_a_message_is_its_english_sentence():
    said = Message("{name} was not found.", name="a.png")
    assert said == "a.png was not found." and isinstance(said, str)


def test_what_is_put_into_a_message_is_never_read_as_a_sentence():
    name = "{count} {0}.png"
    said = Message("{names} and {last}", names=Joined(", ", [name]), last=name)
    assert said == _plain(said) == f"{name} and {name}"


def test_messages_inside_a_message_are_translated_too():
    dutch = {"{names} is gone": "{names} is weg", "{name} (slide {n})": "{name} (dia {n})"}
    said = Message("{names} is gone",
                   names=Joined(", ", [Message("{name} (slide {n})", name="a", n=1), "b"]))
    assert said.put(dutch.__getitem__, None) == "a (dia 1), b is weg"


@pytest.mark.parametrize("n", [1, 2])
def test_a_counted_message_leaves_the_form_to_the_language(n):
    said = Counted("{n} thing", "{n} things", n, n=n)
    assert said == ("1 thing" if n == 1 else "2 things")
    assert said.put(None, lambda one, many, k: f"{one}|{many}|{k}") == (
        f"{n} thing|{n} things|{n}")


@pytest.mark.parametrize("said", [
    Message("{a} {b}", a="{x}", b=Message("two")),
    Counted("one {a}", "many {a}", 2, a="{x}"),
    Joined(", ", [Message("{a}", a="{x}"), "y"]),
])
def test_a_message_survives_the_way_back_from_a_worker(said):
    for again in (pickle.loads(pickle.dumps(said)), copy.deepcopy(said)):
        assert type(again) is type(said) and again == said
        assert _plain(again) == _plain(said)


# ── Everything a build says ───────────────────────────────────────────────────

_PICTURES = ("missing_images", "outside_images", "remote_images",
             "not_allowed_images", "network_images", "large_images",
             "unloaded_images", "slow_images", "excess_images", "damaged_images")
WRONG = [{**{key: ["a{b}.png"] for key in _PICTURES}, "clipped": True,
          "bad_background": "blurple", "empty_agenda": True}] * 6
SETTINGS = [theme_warning("x", "Light"), ratio_warning("1:1", "16:9", ["16:9", "4:3"]),
            logo_warning("a", True), logo_warning("a", False), encoding_warning("a.md")]
FAILURES = [MemoryError(), FileNotFoundError(2, "No", "a"), PermissionError(13, "No", "a"),
            OSError(28, "Full", "a"), KeyError("k")]


def _everything() -> list[str]:
    problem = settings_problem("---\ntitle: a: b\n---\n\n# A\n")
    return (build_warnings(WRONG, SETTINGS, problem)
            + [p.text for p in build_problems(WRONG[:1], SETTINGS, problem)]
            + [describe_failure(e) for e in FAILURES])


def test_every_sentence_can_be_translated():
    assert [s for s in _everything() if not isinstance(s, (Message, Joined))] == []
    assert [s for s in _everything() if _plain(s) != s] == []


def test_a_dutch_writer_reads_no_english(compiled):  # noqa: F811
    out = _run_in(compiled, "from tests.test_in_your_language import _everything\n"
                            "from presence.i18n import said\n"
                            "for s in _everything(): print(said(s), '|', s)").splitlines()
    assert len(out) == len(_everything())
    assert [line for line in out if line.split(" | ")[0] == line.split(" | ")[1]] == []
    first = next(line for line in out if "slide 1" in line and "Picture not found" in line)
    assert first.startswith("Afbeelding niet gevonden: a{b}.png (dia 1).")


def test_the_banner_and_its_list_are_in_dutch(gtk, compiled):  # noqa: F811
    out = _run_in(compiled, """
import gi
gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1")
from gi.repository import Adw
Adw.init()
from presence.problem_list import MessageBanner, ProblemsDialog
from presence.slides.diagnostics import build_problems
found = build_problems([{}, {"clipped": True}])
banner = Adw.Banner()
MessageBanner(banner, None, None).list_problems(found)
print(banner.get_title())
print(ProblemsDialog(found, None, None).rows[0].get_title())
""")
    expected = "Op dia 2 staat meer tekst dan erop past — de rest valt weg."
    assert out.splitlines() == [expected, expected]


def test_a_failed_build_is_explained_in_the_writers_language(gtk, monkeypatch, tmp_path):
    from presence import converter, i18n
    monkeypatch.setattr(i18n, "_", lambda text: text.upper())
    conv = converter.Converter()
    told = []
    monkeypatch.setattr(converter.GLib, "idle_add", lambda call, *args: told.append(args))
    monkeypatch.setattr(conv, "_built", lambda *_a, **_k: (_ for _ in ()).throw(MemoryError()))
    conv._run_in(None, converter._Request(
        "# A", tmp_path, None, conv._app_defaults(), frozenset(), None, True))
    assert told[0][0].startswith("THE BUILD RAN OUT OF MEMORY")


# ── Everything the library raises ─────────────────────────────────────────────

def test_an_error_with_a_message_is_translated_and_another_is_left_alone(monkeypatch):
    from presence import i18n
    monkeypatch.setattr(i18n, "_", lambda text: text.upper())
    assert i18n.said(ValueError(Message("empty zip file"))) == "EMPTY ZIP FILE"
    assert i18n.said(OSError(28, "No space left")) == "[Errno 28] No space left"
    assert i18n.said("as it is") == "as it is"


#: Raised for the code that calls, or in a log; no window shows these.
FOR_THE_CODE = {"TookTooLong", "TooLarge", "RuntimeError", "ComposerError",
                "PermissionError", "IsADirectoryError", "ImportError"}


def _written_out(node: ast.expr) -> bool:
    return isinstance(node, ast.JoinedStr) or (
        isinstance(node, ast.Constant) and isinstance(node.value, str))


def test_no_error_for_a_person_is_plain_english():
    found = []
    for path in scan.library_files():
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call)
                    and node.exc.args and _written_out(node.exc.args[0])
                    and scan._name(node.exc.func) not in FOR_THE_CODE):
                found.append(f"{path.name}:{node.lineno}")
    # A picture that is refused or does not come is noted by its address, and a
    # colour is checked before it is used: these say it to other code.
    assert [f for f in found
            if f.split(":")[0] not in ("sources.py", "web.py", "colours.py")] == []


def test_messages_are_literal_and_filled_in_completely():
    wrong = []
    for path in scan.library_files():
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.Call)
                    and scan._name(node.func) in ("Message", "Counted")):
                continue
            texts = node.args[:2 if scan._name(node.func) == "Counted" else 1]
            given = {kw.arg for kw in node.keywords}
            asked = set()
            for text in texts:
                if not isinstance(text, ast.Constant):
                    wrong.append(f"{path.name}:{node.lineno} is not written out")
                    continue
                asked |= {name for _t, name, _s, _c in string.Formatter().parse(text.value)
                          if name is not None}
            if asked != given:
                wrong.append(f"{path.name}:{node.lineno} {asked ^ given}")
    assert wrong == []


def test_the_problems_of_a_deck_are_the_same_in_the_window_and_the_cli():
    window = [str(p.text) for p in build_problems([{"clipped": True}])]
    assert window == build_warnings([{"clipped": True}])
    assert Problem("plain").text == "plain"
