"""
test_build_interrupt.py — Stopping the program is not a failed build (#25b).

A build that goes wrong puts a sentence in the window's banner.  Ctrl+C in
the terminal and a call to sys.exit() are not the deck going wrong; they are
the program being asked to stop, and must reach whoever asked rather than be
turned into "The build failed with KeyboardInterrupt."
"""

import pytest

pytest.importorskip("gi")


from tests.test_right_pdf import run_build as _run  # noqa: E402


@pytest.fixture
def converter(alone, monkeypatch, tmp_path):
    from presence import converter as conv_mod

    scheduled = []
    monkeypatch.setattr(conv_mod.GLib, "idle_add",
                        lambda fn, *args: scheduled.append((fn.__name__, args)))
    conv = conv_mod.Converter()
    conv.scheduled = scheduled
    conv.out = tmp_path / "talk.pdf"
    return conv


@pytest.mark.parametrize("stop", [KeyboardInterrupt, SystemExit])
def test_a_request_to_stop_is_not_reported_as_a_failed_build(
        converter, monkeypatch, stop):
    def lay_out(*_args, **_kwargs):
        raise stop()
    monkeypatch.setattr(converter, "_built", lay_out)

    with pytest.raises(stop):
        _run(converter, "# A", None, converter.out)
    assert converter.scheduled == []


def test_an_ordinary_error_still_reaches_the_banner(converter, monkeypatch):
    def lay_out(*_args, **_kwargs):
        raise RuntimeError("cairo surface finished")
    monkeypatch.setattr(converter, "_built", lay_out)

    _run(converter, "# A", None, converter.out)
    assert converter.scheduled == [
        ("_on_failure",
         ("The build failed with RuntimeError: cairo surface finished",)),
    ]
