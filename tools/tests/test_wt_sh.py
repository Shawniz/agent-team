"""tools/shell/wt.sh: the wt / wt-resume shell functions, sourced in bash and zsh."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

WT_SH = Path(__file__).resolve().parents[1] / "shell" / "wt.sh"
SHELLS = {"bash": ["bash", "--norc", "--noprofile", "-c"], "zsh": ["zsh", "-f", "-c"]}


@pytest.fixture(params=sorted(SHELLS))
def sh(request, repo, tmp_path, monkeypatch):
    """Run a snippet in a shell that has sourced wt.sh, with a stub `claude` on PATH."""
    assert shutil.which(request.param), f"{request.param} is required for these tests"
    stub_dir = tmp_path / "stub-bin"
    stub_dir.mkdir()
    (stub_dir / "claude").write_text('#!/bin/sh\necho "claude in $PWD"\n')
    (stub_dir / "claude").chmod(0o755)
    monkeypatch.setenv("PATH", f"{stub_dir}{os.pathsep}{os.environ['PATH']}")

    def run(snippet: str) -> subprocess.CompletedProcess[str]:
        script = f'. "{WT_SH}"; cd "{repo.main}" && {snippet}'
        return subprocess.run(
            [*SHELLS[request.param], script], capture_output=True, text=True, check=False
        )

    return run


def test_wt_creates_branch_and_worktree_then_starts_claude_there(sh, repo):
    r = sh('wt issue-7/fix && echo "PWD=$PWD"')
    wt = repo.root / "proj-issue-7-fix"
    assert r.returncode == 0, r.stderr
    # git worktree add prints "HEAD is now at ..." first
    assert r.stdout.splitlines()[-2:] == [f"claude in {wt}", f"PWD={wt}"]
    assert repo.git("branch", "--show-current", cwd=wt) == "issue-7/fix"


def test_wt_needs_a_branch(sh):
    r = sh("wt")
    assert (r.returncode, r.stdout) == (1, "usage: wt <branch>\n")


def test_wt_resume_checks_out_an_existing_branch(sh, repo):
    repo.git("branch", "issue-7/fix")
    r = sh('wt-resume issue-7/fix && echo "PWD=$PWD"')
    wt = repo.root / "proj-issue-7-fix"
    assert r.returncode == 0, r.stderr
    # git worktree add prints "HEAD is now at ..." first
    assert r.stdout.splitlines()[-2:] == [f"claude in {wt}", f"PWD={wt}"]


def test_wt_resume_reuses_an_existing_worktree(sh, repo):
    wt = repo.add_worktree("issue-7/fix")
    r = sh("wt-resume issue-7/fix")
    assert (r.returncode, r.stdout) == (0, f"claude in {wt}\n")
