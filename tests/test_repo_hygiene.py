"""
test_repo_hygiene.py — The repository keeps what is written for it (#28a, #28b).

Two things here are about the repository rather than the app.  CI must use
the GitHub actions that run on a supported Node.js, and a script added under
build-aux/ must not be silently left out of a commit.
"""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))

# The first major of each action that runs on Node.js 24.  Anything older
# runs on Node.js 20, which GitHub has retired.
NODE_24 = {
    "actions/checkout": 5,
    "actions/upload-artifact": 6,
    "actions/download-artifact": 7,
    "actions/setup-python": 6,
    "actions/upload-pages-artifact": 4,
    "actions/deploy-pages": 5,
}

_USES = re.compile(r"uses:\s*([\w.-]+/[\w.-]+)(?:/[\w./-]+)?@v(\d+)")


def test_there_are_workflows_to_check():
    assert WORKFLOWS


@pytest.mark.parametrize("workflow", WORKFLOWS, ids=lambda p: p.name)
def test_every_action_runs_on_a_current_node(workflow):
    for action, major in _USES.findall(workflow.read_text()):
        if action in NODE_24:
            assert int(major) >= NODE_24[action], f"{action}@v{major} in {workflow.name}"


def test_the_pages_upload_keeps_hidden_files():
    # From v4, upload-pages-artifact leaves out dot files unless asked; the
    # Flatpak repository is published exactly as publish-repo.sh built it.
    text = (ROOT / ".github" / "workflows" / "flatpak.yml").read_text()
    step = text[text.index("actions/upload-pages-artifact"):]
    step = step[:step.index("\n\n")]
    assert "include-hidden-files: true" in step


def _check_ignore(path: str) -> subprocess.CompletedProcess:
    """Ask git whether *path* is ignored: 0 yes, 1 no, anything else an error.

    CI runs as root in a container over a checkout the runner's user owns,
    and git refuses such a repository as "dubious ownership" (exit 128)
    unless told to trust it — so this one command is told to.
    """
    return subprocess.run(
        ["git", "-c", f"safe.directory={ROOT}",
         "check-ignore", "--no-index", "-q", path],
        cwd=ROOT, capture_output=True, text=True)


@pytest.mark.skipif(shutil.which("git") is None or not (ROOT / ".git").exists(),
                    reason="needs a git checkout")
@pytest.mark.parametrize("path", ["build-aux/new-script.sh", "release.sh"])
def test_a_new_shell_script_is_not_ignored(path):
    result = _check_ignore(path)
    assert result.returncode == 1, f"{path} would be left out of a commit {result.stderr}"


@pytest.mark.skipif(shutil.which("git") is None or not (ROOT / ".git").exists(),
                    reason="needs a git checkout")
@pytest.mark.parametrize("path", ["src/presence/__pycache__/x.pyc", "deck.autosave"])
def test_generated_files_are_still_ignored(path):
    result = _check_ignore(path)
    assert result.returncode == 0, f"{path} {result.stderr}"
