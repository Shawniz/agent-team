"""wt-done characterization tests (parity with legacy: docs/decisions.md)."""

import os
from pathlib import Path

import pytest

BRANCH = "issue-7/fix"


@pytest.fixture
def done(repo, fake_gh, monkeypatch) -> Path:
    """A pushed worktree with an open PR: everything wt-done needs to pass."""
    wt = repo.add_worktree(BRANCH)
    repo.commit(".gitignore", ".venv/\nnotes.txt\ndata\n", cwd=wt)
    repo.git("push", "-q", "-u", "origin", BRANCH, cwd=wt)
    fake_gh(f"[ \"$*\" = 'pr view {BRANCH} --json state -q .state' ] || exit 9\necho OPEN\n")
    monkeypatch.chdir(wt)
    return wt


def failed(wt: Path, *lines: str) -> str:
    return "".join(f"{line}\n" for line in lines) + f"\nNot removing {wt}.\n"


def test_main_checkout_is_refused(run_tool, repo):
    r = run_tool("wt-done")
    assert (r.returncode, r.stderr) == (
        1,
        "error: this is the main checkout; wt-done only removes linked worktrees\n",
    )


def test_detached_head_is_refused(run_tool, repo, done):
    repo.git("checkout", "-q", "--detach", cwd=done)
    assert run_tool("wt-done").stderr == "error: HEAD is detached\n"


def test_check_only_changes_nothing(run_tool, done):
    r = run_tool("wt-done", "--check")
    assert (r.returncode, r.stdout) == (
        0,
        f"Checks passed for {done} (branch {BRANCH}).\n--check: nothing changed.\n",
    )
    assert done.is_dir()


def test_removes_worktree_and_keeps_branch(run_tool, repo, done):
    r = run_tool("wt-done")
    assert (r.returncode, r.stdout) == (
        0,
        f"Checks passed for {done} (branch {BRANCH}).\n"
        f"Removed worktree {done}. Kept branch {BRANCH}.\n"
        f"For follow-up changes:  wt-resume {BRANCH}\n",
    )
    assert not done.exists()
    assert repo.git("branch", "--list", "--format=%(refname:short)", BRANCH) == BRANCH
    assert str(done) not in repo.git("worktree", "list")


def test_uncommitted_and_untracked_files_block(run_tool, done):
    (done / "README.md").write_text("changed\n")
    (done / "new.txt").write_text("x")
    r = run_tool("wt-done")
    assert r.returncode == 1
    assert r.stdout == failed(
        done, "FAIL: uncommitted or untracked files:", "   M README.md", "  ?? new.txt"
    )


def test_branch_never_pushed(run_tool, repo, fake_gh, monkeypatch):
    wt = repo.add_worktree("issue-8/new")
    fake_gh("echo OPEN\n")
    monkeypatch.chdir(wt)
    r = run_tool("wt-done")
    assert r.stdout == failed(wt, "FAIL: branch 'issue-8/new' has not been pushed to origin")


def test_unpushed_commits(run_tool, repo, done):
    repo.commit("more.txt", "x", cwd=done)
    sha_line = repo.git("log", "--oneline", "-1", cwd=done)
    r = run_tool("wt-done")
    assert r.stdout == failed(done, "FAIL: unpushed commits:", f"  {sha_line}")


@pytest.mark.parametrize(
    ("gh_script", "state"), [("echo CLOSED\n", "CLOSED"), ("echo boom >&2; exit 1\n", "NONE")]
)
def test_pr_must_be_open_or_merged(run_tool, done, fake_gh, gh_script, state):
    fake_gh(gh_script)
    r = run_tool("wt-done", "--check")
    assert r.stdout == failed(done, f"FAIL: PR for '{BRANCH}' is {state} (need OPEN or MERGED)")


def test_merged_pr_passes(run_tool, done, fake_gh):
    fake_gh("echo MERGED\n")
    assert run_tool("wt-done", "--check").returncode == 0


def test_gh_not_installed(run_tool, done, tmp_path, monkeypatch):
    # Rebuild PATH with every directory that has a gh replaced by a copy without it.
    dirs = []
    for i, d in enumerate(os.environ["PATH"].split(os.pathsep)):
        if not (Path(d) / "gh").exists():
            dirs.append(d)
            continue
        farm = tmp_path / f"no-gh-{i}"
        farm.mkdir()
        for exe in Path(d).iterdir():
            if exe.name != "gh":
                (farm / exe.name).symlink_to(exe)
        dirs.append(str(farm))
    monkeypatch.setenv("PATH", os.pathsep.join(dirs))
    r = run_tool("wt-done", "--check")
    assert r.stdout == failed(done, "FAIL: gh not installed; cannot confirm the PR exists")


def test_ignored_files_block_unless_allowed(run_tool, done):
    (done / ".venv" / "lib").mkdir(parents=True)
    (done / ".venv" / "lib" / "x.py").write_text("x")
    (done / "notes.txt").write_text("keep me")
    r = run_tool("wt-done")
    assert r.stdout == failed(
        done,
        "FAIL: ignored files that would be deleted (move them or add to cleanup.allowIgnored):",
        "  notes.txt",
    )


def test_allow_ignored_replaces_the_defaults(run_tool, repo, done):
    (repo.main / ".agentconfig").write_text("[cleanup]\n\tallowIgnored = notes.txt\n")
    (done / ".venv").mkdir()
    (done / ".venv" / "x").write_text("x")
    (done / "notes.txt").write_text("x")
    r = run_tool("wt-done", "--check")
    assert r.stdout == failed(
        done,
        "FAIL: ignored files that would be deleted (move them or add to cleanup.allowIgnored):",
        "  .venv/",
    )


def test_ignored_symlinks_are_removed_and_targets_survive(run_tool, repo, done):
    target = repo.root / "shared-data"
    target.mkdir()
    (target / "big.bin").write_text("x")
    (done / "data").symlink_to(target)
    r = run_tool("wt-done")
    assert r.returncode == 0
    assert r.stdout.splitlines()[1] == "Symlinks to remove: data"
    assert not done.exists()
    assert (target / "big.bin").is_file()


def test_failed_fetch_warns_but_does_not_fail(run_tool, repo, done):
    repo.git("remote", "set-url", "origin", str(repo.root / "gone.git"), cwd=done)
    r = run_tool("wt-done", "--check")
    assert r.returncode == 0
    assert r.stderr.startswith(f"warning: could not fetch {BRANCH} from origin: ")
