"""
test_sandbox_escape.py — The Flatpak cannot run programs outside itself.

Talking to org.freedesktop.Flatpak lets an app start any command on the
host, which undoes the sandbox.  Presence only ever needed it to open a PDF,
and a file launcher does that through a portal.  These tests keep the
permission, and the code that would need it, from coming back.
"""

import json
import pathlib

import pytest

ROOT     = pathlib.Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "io.github.rorynuijens.Presence.json"
SOURCE   = ROOT / "src" / "presence"


def test_the_manifest_does_not_grant_host_commands():
    if not MANIFEST.is_file():
        pytest.skip("Flatpak manifest not present in this checkout")
    args = json.loads(MANIFEST.read_text())["finish-args"]
    assert "--talk-name=org.freedesktop.Flatpak" not in args
    assert not any(a.startswith("--talk-name=org.freedesktop.Flatpak")
                   for a in args)


#: Starts this same Python, inside the sandbox, and nothing else (0033).
WORKER = SOURCE / "slides" / "worker.py"


@pytest.mark.parametrize("marker", ["flatpak-spawn", "import subprocess",
                                    "from subprocess", "os.system("])
def test_no_code_starts_a_program_on_the_host(marker):
    offenders = [str(p.relative_to(ROOT))
                 for p in SOURCE.rglob("*.py") if p != WORKER
                 and marker in p.read_text(encoding="utf-8")]
    assert offenders == []


def test_the_worker_starts_only_this_python(monkeypatch):
    import sys
    from presence.slides import worker
    source = WORKER.read_text(encoding="utf-8")
    assert source.count("subprocess.Popen(") == 1
    assert "os.system(" not in source and "shell=" not in source

    started, real = [], worker.subprocess.Popen

    def popen(command, **how):
        started.append(command)
        return real(command, **how)
    monkeypatch.setattr(worker.subprocess, "Popen", popen)
    with worker.Worker() as made:
        assert made.call(len, "four", stall=30) == 4
    assert [command[0] for command in started] == [sys.executable]
