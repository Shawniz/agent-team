"""wt-check characterization tests (parity with legacy: docs/decisions.md)."""

import os

import pytest

HINT = "\nStart a fresh session from the main checkout with:  wt issue-<N>-<short-slug>\n"


def header(repo, cwd, branch: str) -> str:
    worktrees = "".join(f"  {line}\n" for line in repo.git("worktree", "list").splitlines())
    return f"pwd:      {cwd}\ntoplevel: {cwd}\nbranch:   {branch}\nworktrees:\n{worktrees}\n"


def test_outside_a_repo(run_tool, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    r = run_tool("wt-check")
    assert (r.returncode, r.stdout, r.stderr) == (1, "", "error: not inside a git repository\n")


def test_main_checkout_fails_the_session_check(run_tool, repo):
    r = run_tool("wt-check")
    assert r.returncode == 1
    assert r.stdout == (
        header(repo, repo.main, "main")
        + "FAIL: this is the main checkout, not a linked worktree\n"
        + "FAIL: on protected branch 'main'\n"
        + "FAIL: worktree folder 'proj' does not match branch 'main' (expected 'proj-main'); "
        + "another session's branch may be checked out here\n"
        + HINT
    )


def test_main_checkout_passes_the_commit_guard_silently(run_tool, repo):
    (repo.main / "dirty.txt").write_text("x")
    r = run_tool("wt-check", "--commit")
    assert (r.returncode, r.stdout, r.stderr) == (0, "", "")


@pytest.mark.parametrize("mode", [[], ["--commit"]])
def test_own_clean_worktree_passes(run_tool, repo, monkeypatch, mode):
    wt = repo.add_worktree("issue-7/fix")
    monkeypatch.chdir(wt)
    r = run_tool("wt-check", *mode)
    head = "" if mode else header(repo, wt, "issue-7/fix")
    assert (r.returncode, r.stdout) == (0, head + "OK\nMY_BRANCH=issue-7/fix\n")


def test_folder_must_match_branch(run_tool, repo, monkeypatch):
    wt = repo.add_worktree("issue-7/fix")
    repo.git("switch", "-q", "-c", "issue-8/other", cwd=wt)
    monkeypatch.chdir(wt)
    r = run_tool("wt-check", "--commit")
    assert r.returncode == 1
    assert r.stdout == (
        "FAIL: worktree folder 'proj-issue-7-fix' does not match branch 'issue-8/other' "
        "(expected 'proj-issue-8-other'); another session's branch may be checked out here\n" + HINT
    )


@pytest.mark.parametrize("branch", ["main", "master", "develop", "trunk"])
def test_protected_branch(run_tool, repo, monkeypatch, branch):
    repo.git("switch", "-q", "-c", "parking")
    path = repo.root / f"proj-{branch}"
    repo.git("worktree", "add", "-q", "-B", branch, str(path), "parking")
    monkeypatch.chdir(path)
    r = run_tool("wt-check", "--commit")
    assert r.returncode == 1
    assert r.stdout.startswith(f"FAIL: on protected branch '{branch}'\n")


def test_detached_head(run_tool, repo, monkeypatch):
    wt = repo.add_worktree("issue-7/fix")
    repo.git("checkout", "-q", "--detach", cwd=wt)
    monkeypatch.chdir(wt)
    r = run_tool("wt-check", "--commit")
    assert (r.returncode, r.stdout) == (1, "FAIL: HEAD is detached\n" + HINT)


def test_dirty_tree_fails_only_at_session_start(run_tool, repo, monkeypatch):
    wt = repo.add_worktree("issue-7/fix")
    (wt / "new.txt").write_text("x")
    (wt / "README.md").write_text("changed\n")
    monkeypatch.chdir(wt)
    r = run_tool("wt-check")
    assert r.returncode == 1
    assert r.stdout.endswith(
        "FAIL: uncommitted changes present at session start:\n   M README.md\n  ?? new.txt\n" + HINT
    )
    assert run_tool("wt-check", "--commit").returncode == 0


def test_pwd_is_the_shell_directory_inside_the_worktree(run_tool, repo, monkeypatch):
    wt = repo.add_worktree("issue-7/fix")
    (wt / "src").mkdir()
    monkeypatch.chdir(wt / "src")
    monkeypatch.setenv("PWD", os.getcwd())
    r = run_tool("wt-check")
    assert r.stdout.startswith(f"pwd:      {wt / 'src'}\ntoplevel: {wt}\n")
