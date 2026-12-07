"""The pre-commit hook, using the wt-check and run-checks aliases from PATH."""

import subprocess
from pathlib import Path

import pytest


@pytest.fixture
def hooked(repo, hooks_dir):
    (repo.main / ".agentconfig").write_text("[check]\n\tfast = echo fast-check-ran\n")
    repo.git("config", "core.hooksPath", str(hooks_dir))
    return repo


def commit(where: Path) -> subprocess.CompletedProcess[str]:
    (where / "change.txt").write_text("x")
    subprocess.run(["git", "add", "change.txt"], cwd=where, check=True)
    # git sends hook output to stderr; merge the streams so tests read one transcript.
    return subprocess.run(
        ["git", "commit", "-m", "change"],
        cwd=where,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        check=False,
    )


def test_commit_in_main_checkout_runs_fast_checks(hooked):
    r = commit(hooked.main)
    assert r.returncode == 0, r.stdout
    assert "fast-check-ran" in r.stdout


def test_commit_in_own_worktree_passes(hooked):
    r = commit(hooked.add_worktree("issue-7/fix"))
    assert r.returncode == 0, r.stdout
    assert "fast-check-ran" in r.stdout


def test_commit_in_someone_elses_worktree_is_blocked(hooked):
    wt = hooked.add_worktree("issue-7/fix")
    hooked.git("switch", "-q", "-c", "issue-8/other", cwd=wt)
    r = commit(wt)
    assert r.returncode == 1
    assert "FAIL: worktree folder 'proj-issue-7-fix' does not match branch" in r.stdout
    assert "fast-check-ran" not in r.stdout


def test_failing_fast_check_blocks_the_commit(hooked):
    (hooked.main / ".agentconfig").write_text("[check]\n\tfast = exit 4\n")
    assert commit(hooked.main).returncode == 1
