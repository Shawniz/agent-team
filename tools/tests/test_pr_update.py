"""agt pr-update: is a PR's new head only the base merged in after an approval?"""

import pytest
from fakeapi import Reply

from agt import github, pr_update

PR = "GET /repos/o/r/pulls/9"
COMMENTS = "GET /repos/o/r/issues/9/comments?per_page=100"


@pytest.fixture
def gh(api):
    return github.GitHub("t", api_url=api.url, sleep=lambda s: None)


@pytest.fixture
def branch(repo):
    """A PR branch with one commit (the approved head), and a newer commit on main."""
    wt = repo.add_worktree("issue-7-fix")
    repo.commit("fix.txt", "fix\n", cwd=wt)
    approved = repo.git("rev-parse", "HEAD", cwd=wt)
    repo.commit("other.txt", "other\n")  # another PR merged into main
    repo.git("push", "-q", "origin", "main")
    return wt, approved


def merge_main(repo, wt):
    repo.git("fetch", "-q", "origin", cwd=wt)
    repo.git("merge", "-q", "--no-edit", "origin/main", cwd=wt)
    return repo.git("rev-parse", "HEAD", cwd=wt)


def test_merging_the_base_in_is_an_update(repo, branch):
    wt, approved = branch
    head = merge_main(repo, wt)
    assert pr_update.merges_only(approved, head, "origin/main") == [head]


def test_a_commit_of_its_own_after_the_approval_is_not_an_update(repo, branch):
    wt, approved = branch
    merge_main(repo, wt)
    repo.commit("more.txt", "more\n", cwd=wt)
    head = repo.git("rev-parse", "HEAD", cwd=wt)
    assert pr_update.merges_only(approved, head, "origin/main") is None


def test_merging_another_branch_is_not_an_update(repo, branch):
    wt, approved = branch
    side = repo.add_worktree("side")
    repo.commit("side.txt", "side\n", cwd=side)
    repo.git("merge", "-q", "--no-edit", "side", cwd=wt)
    head = repo.git("rev-parse", "HEAD", cwd=wt)
    assert pr_update.merges_only(approved, head, "origin/main") is None


def test_the_same_head_or_a_rewritten_branch_is_not_an_update(repo, branch):
    wt, approved = branch
    assert pr_update.merges_only(approved, approved, "origin/main") is None
    repo.git("commit", "-q", "--amend", "-m", "rewritten", cwd=wt)
    head = merge_main(repo, wt)
    assert pr_update.merges_only(approved, head, "origin/main") is None


def serve(api, head, comments):
    api.on(PR, Reply(body={"head": {"sha": head}, "base": {"ref": "main"}}))
    api.on(COMMENTS, Reply(body=[{"body": c} for c in comments]))


def test_an_update_of_an_approved_head_says_so_with_its_round(api, gh, repo, branch, capsys):
    wt, approved = branch
    head = merge_main(repo, wt)
    serve(api, head, [f"Review of {approved}: approve, 0 blocking, 1 suggestions (round 2 of 2)."])
    assert pr_update.run(gh, "o/r", 9) == 0
    out = capsys.readouterr().out
    assert out.startswith(f"UPDATE: #9 at {head[:7]} merges origin/main into {approved[:7]}")
    assert "round 2" in out and f"git show --remerge-diff {head}" in out


def test_an_update_after_changes_were_requested_needs_a_full_review(api, gh, repo, branch, capsys):
    wt, approved = branch
    head = merge_main(repo, wt)
    serve(
        api,
        head,
        [f"Review of {approved}: changes-requested, 1 blocking, 0 suggestions (round 1 of 2)."],
    )
    assert pr_update.run(gh, "o/r", 9) == 1
    assert "FULL REVIEW: the last review of #9 requested changes" in capsys.readouterr().out


def test_a_pr_never_reviewed_needs_a_full_review(api, gh, repo, branch, capsys):
    wt, _ = branch
    serve(api, merge_main(repo, wt), [])
    assert pr_update.run(gh, "o/r", 9) == 1
    assert "FULL REVIEW: #9 has no earlier review" in capsys.readouterr().out


def test_it_uses_origin_base_as_it_is_without_fetching(api, gh, repo, branch, capsys):
    # in the reviewer's sandbox a fetch can't write FETCH_HEAD; agt launch fetched the base
    wt, approved = branch
    head = merge_main(repo, wt)
    repo.git("remote", "set-url", "origin", str(repo.root / "unreachable.git"))
    serve(api, head, [f"Review of {approved}: approve, 0 blocking, 0 suggestions (round 1 of 2)."])
    assert pr_update.run(gh, "o/r", 9) == 0
    assert capsys.readouterr().out.startswith("UPDATE:")
