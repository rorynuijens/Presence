"""
test_failure_messages.py — a failed build says why (#13).

Every failure the window did not recognise used to come out as "check your
Markdown for errors", which a build almost never is: the renderer takes any
text.  The sentence now comes from the exception, before it is flattened to
a string, so a file that cannot be written says which file and why.
"""
import errno
import os

import pytest

from presence.slides.diagnostics import describe_failure


def test_permission_names_the_file():
    exc = PermissionError(errno.EACCES, "Permission denied", "/home/a/talk.pdf")
    assert describe_failure(exc) == "Presence is not allowed to write talk.pdf."


def test_a_missing_file_names_the_file():
    exc = FileNotFoundError(errno.ENOENT, "No such file or directory", "/x/logo.png")
    assert describe_failure(exc) == "logo.png was not found."


def test_other_os_errors_give_the_reason():
    exc = OSError(errno.ENOSPC, "No space left on device", "/x/talk.pdf")
    assert describe_failure(exc) == "Could not use talk.pdf: No space left on device."


def test_the_librarys_own_sentences_pass_through():
    assert (describe_failure(ValueError("Unknown ratio '5:4'. Choose 16:9 or 4:3"))
            == "Unknown ratio '5:4'. Choose 16:9 or 4:3.")


def test_anything_else_names_the_error_not_the_markdown():
    said = describe_failure(RuntimeError("cairo surface finished\nTraceback…"))
    assert said == "The build failed with RuntimeError: cairo surface finished"
    assert "markdown" not in said.lower()


def test_a_wordless_error_still_names_itself():
    assert describe_failure(KeyError()) == "The build failed with KeyError."


def test_a_long_message_is_cut_to_one_banner_line():
    said = describe_failure(RuntimeError("x" * 1000))
    assert len(said) < 260 and said.endswith("…")


def test_memory():
    assert "memory" in describe_failure(MemoryError())


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write anywhere")
def test_the_converter_reports_an_unwritable_output(tmp_path):
    pytest.importorskip("gi")
    pytest.importorskip("weasyprint")
    from gi.repository import GLib
    from presence.converter import Converter

    locked = tmp_path / "locked"
    locked.mkdir()
    locked.chmod(0o500)
    try:
        conv = Converter(theme="light")
        said, loop = [], GLib.MainLoop()
        conv.connect("conversion-failed", lambda _c, m: (said.append(m), loop.quit()))
        conv.connect("conversion-complete", lambda *_: loop.quit())
        conv.convert("# One\n\nWords.\n", tmp_path, locked / "talk.pdf")
        GLib.timeout_add_seconds(60, loop.quit)
        loop.run()
    finally:
        locked.chmod(0o700)
    assert said == ["Presence is not allowed to write talk.pdf."]
