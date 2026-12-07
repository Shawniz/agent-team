"""agt.gitutil: the port of tools/legacy/lib/common.sh's git helpers."""

import pytest

from agt import gitutil
from agt.errors import AgtError


def test_outside_a_repo_is_an_error(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(AgtError, match="^not inside a git repository$"):
        gitutil.require_git_repo()


def test_main_checkout(repo):
    gitutil.require_git_repo()
    assert gitutil.toplevel() == repo.main
    assert gitutil.main_checkout() == repo.main
    assert gitutil.in_linked_worktree() is False
    assert gitutil.current_branch() == "main"


def test_linked_worktree_from_a_subdirectory(repo, monkeypatch):
    wt = repo.add_worktree("feature/x")
    (wt / "sub").mkdir()
    monkeypatch.chdir(wt / "sub")
    assert gitutil.toplevel() == wt
    assert gitutil.main_checkout() == repo.main
    assert gitutil.in_linked_worktree() is True
    assert gitutil.current_branch() == "feature/x"


def test_detached_head_has_no_branch(repo):
    repo.git("checkout", "-q", "--detach")
    assert gitutil.current_branch() == ""


@pytest.mark.parametrize("where", ["main", "worktree"])
def test_expected_wt_name_uses_main_checkout_name(repo, monkeypatch, where):
    wt = repo.add_worktree("feature/x")
    monkeypatch.chdir(repo.main if where == "main" else wt)
    assert gitutil.expected_wt_name("issue-12/fix-login") == "proj-issue-12-fix-login"


def test_base_branch_prefers_pr_base(repo):
    (repo.main / ".agentconfig").write_text("[pr]\n\tbase = origin/develop\n")
    assert gitutil.base_branch() == "origin/develop"


def test_base_branch_uses_origin_head(repo):
    assert gitutil.base_branch() == "origin/main"


def test_base_branch_falls_back_to_known_names(repo):
    repo.git("remote", "set-head", "origin", "--delete")
    repo.git("branch", "-q", "-m", "main", "master")
    repo.git("update-ref", "-d", "refs/remotes/origin/main")
    assert gitutil.base_branch() == "master"


def test_base_branch_not_found(repo):
    repo.git("remote", "set-head", "origin", "--delete")
    repo.git("update-ref", "-d", "refs/remotes/origin/main")
    repo.git("branch", "-q", "-m", "main", "trunk")
    with pytest.raises(AgtError, match="cannot find a base branch; set pr.base in .agentconfig"):
        gitutil.base_branch()


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/acme/widgets.git",
        "https://github.com/acme/widgets",
        "git@github.com:acme/widgets.git",
        "ssh://git@github.com/acme/widgets.git",
    ],
)
def test_github_repo_from_origin(repo, url):
    repo.git("remote", "set-url", "origin", url)
    assert gitutil.github_repo() == "acme/widgets"


def test_non_github_origin_is_an_error(repo):
    with pytest.raises(AgtError, match="origin is not a GitHub repo: "):
        gitutil.github_repo()
