"""agt launch engineer: claim, worktree, headless work-issue session (SPEC 7.3, 7.4)."""

import json
import os

import pytest
from fakeapi import Reply

from agt import apps, claim, github, launch, pause
from agt.errors import AgtError

ISSUE = "GET /repos/o/r/issues/7"


@pytest.fixture(autouse=True)
def setup(tmp_path, monkeypatch, fake_gh):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg"))
    monkeypatch.setattr(claim, "SETTLE", 0)
    fake_gh("exit 0\n")


@pytest.fixture
def gh(api):
    return github.GitHub("t", api_url=api.url, sleep=lambda s: None)


class Starter:
    def __init__(self):
        self.calls = []

    def __call__(self, cmd, **kwargs):
        self.calls.append({"cmd": cmd, **kwargs})
        return type("Proc", (), {"pid": 4242})()


def labels(*names):
    return [{"name": n} for n in names]


def issue(*names, title="Fix the login page", blocked_by=0):
    deps = {"blocked_by": blocked_by, "total_blocked_by": blocked_by + 1}
    body = {"title": title, "labels": labels(*names), "state": "open"}
    return Reply(body=body | {"issue_dependencies_summary": deps})


BOT = apps.Identity(
    token="x", login="agt-engineer[bot]", email="2+agt-engineer[bot]@x", expires_at=""
)


def run(gh, starter, mode=None, live=()):
    launches = launch.Launches("o/r", alive=lambda pid, program: pid in live)
    return launch.engineer(
        gh, "o/r", 7, mode, start=starter, launches=launches, identity=lambda role, repo: BOT
    )


def entries():
    return launch.Launches("o/r").entries()


def test_new_work_claims_makes_a_worktree_and_starts_work_issue(api, gh, repo, capsys):
    api.on(ISSUE, issue("ready"), issue("ready"), issue("ready", "in-progress:eng-1"))
    api.on("POST /repos/o/r/labels", Reply(201, {}))
    api.on("POST /repos/o/r/issues/7/labels", Reply(body=labels("ready", "in-progress:eng-1")))
    starter = Starter()
    assert run(gh, starter) == 0
    wt = repo.root / "proj-issue-7-fix-the-login-page"
    assert repo.git("branch", "--show-current", cwd=wt) == "issue-7-fix-the-login-page"
    (call,) = starter.calls
    assert call["cmd"][:3] == [
        "claude",
        "-p",
        "/work-issue 7\n\nYou are engineer eng-1: your claim label is in-progress:eng-1.",
    ]
    assert call["cwd"] == wt
    assert call["start_new_session"] is True
    assert call["env"]["AGT_GUARD_ROOT"] == str(wt)
    assert "bin-engineer" in call["env"]["PATH"].split(os.pathsep)[0]
    assert call["env"]["GIT_AUTHOR_NAME"] == call["env"]["GIT_COMMITTER_NAME"] == BOT.login
    (entry,) = entries()
    assert (entry["role"], entry["number"], entry["name"], entry["pid"]) == (
        "engineer",
        7,
        "eng-1",
        4242,
    )
    assert entry["worktree"] == str(wt)
    assert "LAUNCHED: engineer eng-1 on #7" in capsys.readouterr().out


def test_paused_refuses_before_touching_anything(api, gh, repo, capsys):
    pause.run("o/r", pause=True)
    capsys.readouterr()
    assert run(gh, Starter()) == 1
    assert capsys.readouterr().out.startswith("REFUSED: o/r is paused")
    assert api.requests == []


def test_limit_counts_live_engineer_sessions(api, gh, repo, capsys):
    launch.Launches("o/r").record({"role": "engineer", "number": 5, "name": "eng-1", "pid": 11})
    starter = Starter()
    assert run(gh, starter, live={11}) == 1
    assert "team.maxEngineers is 1" in capsys.readouterr().out
    assert starter.calls == [] and api.requests == []


def test_a_running_session_for_the_issue_refuses(api, gh, repo, capsys):
    launch.Launches("o/r").record({"role": "engineer", "number": 7, "name": "eng-1", "pid": 11})
    assert run(gh, Starter(), mode="resume", live={11}) == 1
    assert "already running" in capsys.readouterr().out


def test_a_launch_refused_for_a_running_session_waits_for_it(api, gh, repo, capsys):
    launch.Launches("o/r").record({"role": "engineer", "number": 7, "name": "eng-1", "pid": 11})
    assert run(gh, Starter(), mode="pr-feedback", live={11}) == 1
    assert "agt watch starts it when that session ends" in capsys.readouterr().out
    assert launch.waiting("o/r") == [{"role": "engineer", "number": 7, "mode": "pr-feedback"}]
    launch.wait_for("o/r", "engineer", 7, "resume")  # the latest request wins
    assert launch.waiting("o/r") == [{"role": "engineer", "number": 7, "mode": "resume"}]


def test_a_reviewer_refused_for_a_running_review_of_an_older_head_waits_for_it(api, gh, repo):
    launch.Launches("o/r").record(
        {"role": "reviewer", "number": 12, "pid": 11, "program": "codex", "sha": "b" * 40}
    )
    open_pr(api, "a" * 40)
    assert review(gh, Starter(), live={11}) == 1
    assert launch.waiting("o/r") == [{"role": "reviewer", "number": 12, "mode": None}]
    open_pr(api, "a" * 40)
    assert review(gh, Starter(), live={11}, again=True) == 1
    assert launch.waiting("o/r") == [{"role": "reviewer", "number": 12, "mode": "again"}]


def test_only_ready_issues_are_launched(api, gh, repo, capsys):
    api.on(ISSUE, issue("needs-info"))
    assert run(gh, Starter()) == 1
    assert "not labelled ready" in capsys.readouterr().out
    assert [r["route"] for r in api.requests] == [ISSUE]


@pytest.mark.parametrize("mode", [None, "resume", "pr-feedback"])
def test_an_issue_waiting_on_the_owner_is_not_launched(api, gh, repo, capsys, mode):
    api.on(ISSUE, issue("ready", "needs-owner", "in-progress:eng-1"))
    starter = Starter()
    assert run(gh, starter, mode=mode) == 1
    assert "#7 is waiting on the owner (needs-owner)" in capsys.readouterr().out
    assert starter.calls == [] and entries() == []
    assert [r["route"] for r in api.requests] == [ISSUE]


def test_a_refused_claim_starts_nothing(api, gh, repo, capsys):
    api.on(ISSUE, issue("ready", "in-progress:eng-9"), issue("ready", "in-progress:eng-9"))
    starter = Starter()
    assert run(gh, starter) == 1
    assert "already claimed by eng-9" in capsys.readouterr().out
    assert starter.calls == [] and entries() == []


BLOCKERS = "GET /repos/o/r/issues/7/dependencies/blocked_by?per_page=100"


def test_an_issue_blocked_by_an_open_issue_waits(api, gh, repo, capsys):
    api.on(ISSUE, issue("ready", blocked_by=1))
    api.on(BLOCKERS, Reply(body=[{"number": 5, "state": "open"}, {"number": 4, "state": "closed"}]))
    starter = Starter()
    assert run(gh, starter) == 1
    assert "BLOCKED: #7 waits on #5" in capsys.readouterr().out
    assert starter.calls == [] and entries() == []
    assert [r["route"] for r in api.requests] == [ISSUE, BLOCKERS]  # not claimed


def test_resuming_blocked_work_already_started_is_allowed(api, gh, repo):
    push_branch(repo, "issue-7-fix")
    api.on(ISSUE, issue("ready", "in-progress:eng-1", blocked_by=1))
    assert run(gh, Starter(), mode="resume") == 0


def push_branch(repo, branch):
    wt = repo.add_worktree(branch)
    repo.commit("work.txt", "wip\n", cwd=wt)
    repo.git("push", "-q", "origin", branch, cwd=wt)
    repo.git("worktree", "remove", str(wt))
    repo.git("branch", "-q", "-D", branch)


@pytest.mark.parametrize("mode", ["resume", "update"])
def test_resume_restarts_the_claimed_engineer_in_its_branch(api, gh, repo, mode):
    push_branch(repo, "issue-7-fix")
    api.on(ISSUE, issue("ready", "in-progress:eng-2"))
    starter = Starter()
    assert run(gh, starter, mode=mode) == 0
    wt = repo.root / "proj-issue-7-fix"
    assert (wt / "work.txt").read_text() == "wip\n"
    assert starter.calls[0]["cmd"][2].startswith(f"/work-issue 7 {mode}\n\nYou are engineer eng-2")
    assert entries()[0]["mode"] == mode


def test_update_is_a_mode_on_the_command_line():
    assert launch.MODES == ("resume", "pr-feedback", "update")


def test_resume_reuses_an_existing_worktree(api, gh, repo):
    wt = repo.add_worktree("issue-7-fix")
    api.on(ISSUE, issue("in-progress:eng-1"))
    starter = Starter()
    assert run(gh, starter, mode="pr-feedback") == 0
    assert starter.calls[0]["cwd"] == wt


def test_resume_needs_exactly_one_claim(api, gh, repo, capsys):
    api.on(ISSUE, issue("ready"))
    assert run(gh, Starter(), mode="resume") == 1
    assert "no single claim" in capsys.readouterr().out


def test_feedback_without_a_branch_is_an_error(api, gh, repo):
    api.on(ISSUE, issue("in-progress:eng-1"))
    with pytest.raises(AgtError, match="no issue-7-\\* branch"):
        run(gh, Starter(), mode="pr-feedback")


@pytest.mark.parametrize(
    ("title", "expected"),
    [("Fix the login page", "fix-the-login-page"), ("!!!", "work"), ("a" * 60, "a" * 40)],
)
def test_slug(title, expected):
    assert launch.slug(title) == expected


def test_alive_needs_a_running_claude_process():
    assert not launch.alive(os.getpid())  # running, but not claude
    assert not launch.alive(2**22 + 12345)  # no such process


def test_log_is_one_json_object_per_line(repo):
    log = launch.Launches("o/r")
    log.record({"role": "engineer", "number": 1, "name": "eng-1", "pid": 1})
    log.record({"role": "engineer", "number": 2, "name": "eng-2", "pid": 2})
    lines = log.path.read_text().splitlines()
    assert [json.loads(line)["number"] for line in lines] == [1, 2]


def claimed_ok(api):
    api.on(ISSUE, issue("ready"), issue("ready"), issue("ready", "in-progress:eng-1"))
    api.on("POST /repos/o/r/labels", Reply(201, {}))
    api.on("POST /repos/o/r/issues/7/labels", Reply(body=labels("ready", "in-progress:eng-1")))
    # release re-reads the issue, then removes the label
    api.on(ISSUE, issue("ready", "in-progress:eng-1"))
    api.on("DELETE /repos/o/r/issues/7/labels/in-progress%3Aeng-1", Reply(body=[]))


def released(api):
    return "DELETE /repos/o/r/issues/7/labels/in-progress%3Aeng-1" in [
        r["route"] for r in api.requests
    ]


def test_a_failed_worktree_releases_the_claim(api, gh, repo):
    claimed_ok(api)
    (repo.root / "proj-issue-7-fix-the-login-page").mkdir()  # a leftover folder
    with pytest.raises(AgtError, match="already exists"):
        run(gh, Starter())
    assert released(api)
    assert entries() == []


def test_a_session_that_cannot_start_releases_the_claim(api, gh, repo):
    claimed_ok(api)

    def no_claude(cmd, **kwargs):
        raise FileNotFoundError("claude")

    with pytest.raises(FileNotFoundError):
        run(gh, no_claude)
    assert released(api)
    assert entries() == []


# ------------------------------------------------------------------------ reviewer

PR = "GET /repos/o/r/pulls/12"
VERDICTS = "GET /repos/o/r/issues/12/comments?per_page=100"


def open_pr(api, sha, verdicts=()):
    api.on(PR, Reply(body={"state": "open", "head": {"sha": sha}, "base": {"ref": "main"}}))
    api.on(
        VERDICTS, Reply(body=[{"body": f"Review of {v}: approve, 0 blocking"} for v in verdicts])
    )


def push_pr_head(repo):
    """A commit on a branch, published as refs/pull/12/head the way GitHub does."""
    wt = repo.add_worktree("feature")
    repo.commit("feature.txt", "new\n", cwd=wt)
    repo.git("push", "-q", "origin", "feature:refs/pull/12/head", cwd=wt)
    return repo.git("rev-parse", "HEAD", cwd=wt)


def review(gh, starter, live=(), again=False):
    launches = launch.Launches("o/r", alive=lambda pid, program: pid in live)
    return launch.reviewer(gh, "o/r", 12, start=starter, launches=launches, again=again)


def test_reviewer_runs_codex_on_the_pr_head_in_its_own_worktree(api, gh, repo, capsys):
    sha = push_pr_head(repo)
    open_pr(api, sha, verdicts=["b" * 40])  # an older head's review doesn't count
    starter = Starter()
    assert review(gh, starter) == 0
    wt = repo.root / "proj-review-12"
    assert repo.git("rev-parse", "HEAD", cwd=wt) == sha
    (call,) = starter.calls
    assert call["cmd"][:2] == ["codex", "exec"]
    assert call["cmd"][-1] == "$review-pr 12"
    assert call["cmd"][call["cmd"].index("--sandbox") + 1] == "workspace-write"
    assert call["cwd"] == wt and call["start_new_session"] is True
    assert "GIT_AUTHOR_NAME" not in call["env"]
    (entry,) = entries()
    assert (entry["role"], entry["number"], entry["sha"], entry["program"]) == (
        "reviewer",
        12,
        sha,
        "codex",
    )
    assert f"LAUNCHED: reviewer on #12 at {sha[:7]}" in capsys.readouterr().out


def test_reviewer_launch_fetches_the_base_for_agt_pr_update(api, gh, repo):
    # the session's sandbox can't write the worktree's git data, so it can't fetch itself
    sha = push_pr_head(repo)
    elsewhere = repo.add_worktree("elsewhere")
    repo.commit("base.txt", "base\n", cwd=elsewhere)
    repo.git("push", "-q", "origin", "elsewhere:main", cwd=elsewhere)
    repo.git("update-ref", "refs/remotes/origin/main", "main")  # this checkout's is stale
    base = repo.git("rev-parse", "HEAD", cwd=elsewhere)
    open_pr(api, sha)
    assert review(gh, Starter()) == 0
    assert repo.git("rev-parse", "origin/main", cwd=repo.root / "proj-review-12") == base


def test_a_re_review_moves_the_worktree_to_the_new_head(api, gh, repo):
    old = push_pr_head(repo)
    open_pr(api, old)
    review(gh, Starter())
    wt = repo.add_worktree("feature-2")
    repo.commit("more.txt", "more\n", cwd=wt)
    new = repo.git("rev-parse", "HEAD", cwd=wt)
    repo.git("push", "-q", "-f", "origin", "feature-2:refs/pull/12/head", cwd=wt)
    open_pr(api, new, verdicts=[old])
    assert review(gh, Starter()) == 0
    assert repo.git("rev-parse", "HEAD", cwd=repo.root / "proj-review-12") == new


def test_one_reviewer_per_pr(api, gh, repo, capsys):
    launch.Launches("o/r").record({"role": "reviewer", "number": 12, "pid": 11, "program": "codex"})
    open_pr(api, "a" * 40)
    assert review(gh, Starter(), live={11}) == 1
    assert "already running" in capsys.readouterr().out


def test_a_head_being_reviewed_is_not_queued_again(api, gh, repo, capsys):
    sha = "a" * 40
    launch.Launches("o/r").record(
        {"role": "reviewer", "number": 12, "pid": 11, "program": "codex", "sha": sha}
    )
    open_pr(api, sha)
    assert review(gh, Starter(), live={11}) == 0
    assert f"NOT NEEDED: a reviewer is already reviewing #12 at {sha[:7]}" in (
        capsys.readouterr().out
    )
    assert launch.waiting("o/r") == []


def test_a_reviewed_head_is_reviewed_again_only_when_asked(api, gh, repo, capsys):
    sha = push_pr_head(repo)
    open_pr(api, sha, verdicts=[sha])
    starter = Starter()
    assert review(gh, starter) == 0
    assert f"NOT NEEDED: #12 at {sha[:7]} is already reviewed" in capsys.readouterr().out
    assert starter.calls == [] and entries() == []
    open_pr(api, sha, verdicts=[sha])
    assert review(gh, starter, again=True) == 0
    assert len(starter.calls) == 1


def test_reviewer_refused_while_paused_or_for_a_closed_pr(api, gh, repo, capsys):
    api.on(PR, Reply(body={"state": "closed", "head": {"sha": "a" * 40}}))
    assert review(gh, Starter()) == 1
    assert "is closed" in capsys.readouterr().out
    pause.run("o/r", pause=True)
    assert review(gh, Starter()) == 1


def test_a_pr_waiting_on_the_owner_gets_no_reviewer(api, gh, repo, capsys):
    api.on(
        PR,
        Reply(body={"state": "open", "head": {"sha": "a" * 40}, "labels": labels("needs-owner")}),
    )
    starter = Starter()
    assert review(gh, starter) == 1
    assert "#12 is waiting on the owner (needs-owner)" in capsys.readouterr().out
    assert starter.calls == [] and entries() == []


def test_a_closed_prs_review_worktree_is_removed(api, gh, repo, capsys):
    sha = push_pr_head(repo)
    open_pr(api, sha)
    review(gh, Starter())
    wt = repo.root / "proj-review-12"
    assert wt.is_dir()
    launch.remove_review_worktree(12)
    assert not wt.exists()
    assert "REMOVED: review worktree for #12" in capsys.readouterr().out
    launch.remove_review_worktree(12)  # none left: nothing to do
    assert capsys.readouterr().out == ""


def test_a_review_worktree_with_changes_is_kept(api, gh, repo, capsys):
    sha = push_pr_head(repo)
    open_pr(api, sha)
    review(gh, Starter())
    wt = repo.root / "proj-review-12"
    (wt / "notes.txt").write_text("left by the reviewer\n")
    launch.remove_review_worktree(12)
    assert wt.is_dir()
    assert "KEPT: review worktree for #12" in capsys.readouterr().out


def test_liveness_checks_the_program_it_launched():
    assert launch.alive(os.getpid(), program="python")
    assert not launch.alive(os.getpid(), program="codex")


@pytest.mark.parametrize(
    ("log", "done"),
    [
        ('{"type": "result", "subtype": "success", "is_error": false}', True),
        ('{"type": "result", "is_error": true}', False),  # ended, but failed
        ('{"type": "res', False),  # cut off mid-write
        ("", False),
        (None, False),  # no log at all
    ],
)
def test_finished_reads_claudes_final_result(tmp_path, log, done):
    path = tmp_path / "s.log"
    if log is not None:
        path.write_text(log)
    assert launch.finished({"log": str(path)}) is done


def test_finished_for_codex_is_its_last_message_file(tmp_path):
    entry = {"log": str(tmp_path / "r.log"), "program": "codex"}
    assert not launch.finished(entry)
    launch.last_message(tmp_path / "r.log").write_text("")
    assert not launch.finished(entry)
    launch.last_message(tmp_path / "r.log").write_text("Changes requested.")
    assert launch.finished(entry)


def test_a_merge_only_escalation_is_no_freeze():
    """Only the merge waits on the owner; reviews and updates go on (sandbox run, gap 29)."""
    item = {"labels": [{"name": "needs-owner-merge"}]}
    assert launch.waiting_on_owner(item, 12) is False
