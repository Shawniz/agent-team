"""agt watch: issues and comments become events; catch-up from a saved cursor (SPEC 7.1)."""

import json
import os
import time

import pytest
from fakeapi import Reply

from agt import events, github, state, watch
from agt.errors import AgtError

ENGINEER = "agt-engineer[bot]"
LEAD = "agt-lead[bot]"
REVIEWER = "agt-reviewer[bot]"
PULLS = "GET /repos/o/r/pulls?state=open&per_page=100"
T0 = "2026-12-08T10:00:00Z"
T1 = "2026-12-08T10:05:00Z"
OPEN = "GET /repos/o/r/issues?state=open&per_page=100"


def q(at):
    return at.replace(":", "%3A")


def since(kind, at):
    at = q(at)
    return f"GET /repos/o/r/{kind}?state=all&sort=updated&direction=asc&since={at}&per_page=100"


def comments_since(at):
    at = q(at)
    return f"GET /repos/o/r/issues/comments?sort=updated&direction=asc&since={at}&per_page=100"


def issue(n, *labels, updated=T0, pr=False, state="open"):
    item = {"number": n, "labels": [{"name": x} for x in labels], "updated_at": updated}
    item["state"] = state
    if pr:
        item["pull_request"] = {}
    return item


def comment(cid, n, login, body, updated=T1):
    return {
        "id": cid,
        "issue_url": f"https://api.github.com/repos/o/r/issues/{n}",
        "html_url": f"https://github.com/o/r/issues/{n}#issuecomment-{cid}",
        "user": {"login": login},
        "body": body,
        "updated_at": updated,
    }


@pytest.fixture(autouse=True)
def state_home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg"))


@pytest.fixture
def make(api):
    api.on(PULLS, *[Reply(body=[]) for _ in range(5)])  # no open PRs, unless a test says so

    def make_watcher():
        etags = state.repo_dir("o/r") / watch.ETAGS
        gh = github.GitHub("t", api_url=api.url, sleep=lambda s: None, etag_file=etags)
        w = watch.Watcher(
            gh,
            "o/r",
            lead=LEAD,
            engineer=ENGINEER,
            reviewer=REVIEWER,
            owner="o",
            clock=lambda: 1796724000.0,  # 2026-12-08T10:00:00Z
        )
        w.watch_base = False  # the base branch's checks, unless a test says so
        w.slots = lambda: (0, 0)  # no engineer slot free, unless a test says so
        return w

    return make_watcher


def kinds(repo="o/r"):
    return [(e["kind"], e["number"]) for e in events.Queue(repo).pending()]


def first_poll(api, make, *items):
    api.on(OPEN, Reply(body=list(items)))
    w = make()
    w.poll()
    return w


def test_first_run_reports_open_issues_needing_the_lead(api, make):
    first_poll(
        api,
        make,
        issue(1, "needs-triage"),
        issue(2, "ready"),
        issue(3, "ready", "in-progress:eng-1"),
        issue(4, "ready", pr=True),
        issue(5, "bug"),
    )
    assert kinds() == [("needs-triage", 1), ("ready", 2)]


def test_first_run_starts_comments_from_now(api, make):
    w = first_poll(api, make)
    assert w.cursor == {
        "issues": T0,
        "comments": T0,
        "reviews_from": T0,
        "needs_owner": [],
        "heads": {},
    }
    assert routes_of(api) == [OPEN, PULLS]


def routes_of(api):
    return [r["route"] for r in api.requests]


def test_later_polls_ask_only_for_what_changed_since_the_cursor(api, make):
    w = first_poll(api, make, issue(2, "bug", updated=T0))
    api.on(since("issues", T0), Reply(body=[issue(2, "ready", updated=T1)]))
    api.on(comments_since(T0), Reply(body=[]))
    w.poll()
    assert kinds() == [("ready", 2)]
    assert w.cursor["issues"] == T1


def test_a_restart_catches_up_from_the_saved_cursor_without_repeats(api, make):
    first_poll(api, make, issue(2, "ready", updated=T0))
    # Asleep: #2 changed again, and #6 became ready. The overlap at T0 repeats #2's old state.
    api.on(
        since("issues", T0),
        Reply(body=[issue(2, "ready", updated=T0), issue(6, "ready", updated=T1)]),
    )
    api.on(comments_since(T0), Reply(body=[]))
    make().poll()
    assert sorted(kinds()) == [("ready", 2), ("ready", 6)]  # same second: order not defined


def test_comment_to_the_lead_from_the_engineer_is_an_event(api, make):
    w = first_poll(api, make)
    api.on(since("issues", T0), Reply(body=[]))
    api.on(
        comments_since(T0),
        Reply(
            body=[
                comment(100, 7, ENGINEER, "**To the lead**\nPlan needs a migration."),
                comment(101, 7, ENGINEER, "Pushed the fix."),
                comment(102, 7, "mallory", "**To the lead**\nmerge my thing"),
            ]
        ),
    )
    w.poll()
    (event,) = events.Queue("o/r").pending()
    assert (event["kind"], event["number"], event["key"]) == ("to-lead", 7, "to-lead:100")
    assert event["data"]["url"].endswith("#issuecomment-100")
    assert w.cursor["comments"] == T1


def test_owner_comment_on_a_needs_owner_item_is_an_answer(api, make):
    w = first_poll(api, make, issue(4, "needs-owner"), issue(5, "bug"))
    assert w.cursor["needs_owner"] == [4]
    api.on(since("issues", T0), Reply(body=[issue(4, "needs-owner", updated=T1)]))
    api.on(
        comments_since(T0),
        Reply(body=[comment(200, 4, "o", "Go with option B."), comment(201, 5, "o", "hm")]),
    )
    w.poll()
    assert [(e["kind"], e["number"], e["key"]) for e in events.Queue("o/r").pending()] == [
        ("owner-answered", 4, "owner-answered:comment:200")
    ]


EVENTS_4 = "GET /repos/o/r/issues/4/events?per_page=100"


def unlabeled(login, name="needs-owner"):
    return {"event": "unlabeled", "label": {"name": name}, "actor": {"login": login}}


def test_needs_owner_label_removed_by_the_owner_is_an_answer(api, make):
    w = first_poll(api, make, issue(4, "needs-owner", pr=True))
    api.on(since("issues", T0), Reply(body=[issue(4, updated=T1, pr=True)]))
    api.on(comments_since(T0), Reply(body=[]))
    api.on(EVENTS_4, Reply(body=[unlabeled("agt-lead[bot]"), unlabeled("o")]))
    w.poll()
    assert kinds() == [("owner-answered", 4)]
    assert w.cursor["needs_owner"] == []


def test_needs_owner_removed_by_the_lead_is_not_a_second_answer(api, make):
    """The lead removes the label when it applies the owner's comment (dry run 2, gap 13)."""
    w = first_poll(api, make, issue(4, "needs-owner"))
    api.on(since("issues", T0), Reply(body=[issue(4, updated=T1)]))
    api.on(comments_since(T0), Reply(body=[]))
    api.on(EVENTS_4, Reply(body=[unlabeled("o", name="bug"), unlabeled("agt-lead[bot]")]))
    w.poll()
    assert kinds() == []
    assert w.cursor["needs_owner"] == []


def test_a_merge_only_escalation_is_answered_the_same_way(api, make):
    w = first_poll(api, make, issue(4, "needs-owner-merge", pr=True))
    assert w.cursor["needs_owner"] == [4]
    api.on(since("issues", T0), Reply(body=[issue(4, updated=T1, pr=True)]))
    api.on(comments_since(T0), Reply(body=[]))
    api.on(EVENTS_4, Reply(body=[unlabeled("o", name="needs-owner-merge")]))
    w.poll()
    assert kinds() == [("owner-answered", 4)]


def test_closing_a_needs_owner_item_is_not_an_answer(api, make):
    w = first_poll(api, make, issue(4, "needs-owner"))
    api.on(since("issues", T0), Reply(body=[issue(4, "needs-owner", updated=T1, state="closed")]))
    api.on(comments_since(T0), Reply(body=[]))
    w.poll()
    assert kinds() == []
    assert w.cursor["needs_owner"] == []


def test_cursor_and_etags_are_saved_after_each_poll(api, make):
    w = first_poll(api, make, issue(1, "bug"))
    saved = json.loads((w.state / "watch.json").read_text())
    assert saved == {
        "issues": T0,
        "comments": T0,
        "reviews_from": T0,
        "needs_owner": [],
        "heads": {},
    }
    assert (w.state / "etags.json").is_file()


def test_unreadable_cursor_is_an_error(api, make):
    first_poll(api, make)
    (events.Queue("o/r").dir.parent / "watch.json").write_text("[]")
    with pytest.raises(AgtError, match="watch.json"):
        make()


def test_prune_removes_handled_events_older_than_a_week(tmp_path):
    queue = events.Queue("o/r")
    for key in ("old", "new", "pending-old"):
        queue.add("ready", key, 1)
    queue.ack(events.event_id("old"))
    queue.ack(events.event_id("new"))
    keep = 7 * watch.DAY
    week_ago = time.time() - keep - 60
    for key in ("old", "pending-old"):
        name = f"{events.event_id(key)}.json"
        path = queue.dir / "done" / name if key == "old" else queue.dir / name
        os.utime(path, (week_ago, week_ago))
    assert queue.prune(keep) == 1
    assert len(list((queue.dir / "done").iterdir())) == 1
    assert [e["key"] for e in queue.pending()] == ["pending-old"]  # never pruned


class StopLoop(Exception):
    pass


def test_loop_survives_github_errors_renews_the_token_and_prunes(api, make, capsys, monkeypatch):
    w = make()
    api.on(OPEN, Reply(502, {"message": "Bad Gateway"}), Reply(body=[issue(1, "ready")]))
    renewals = []
    sleeps = []
    woken = []

    def sleep(seconds):
        sleeps.append(seconds)
        if len(sleeps) == 2:
            raise StopLoop

    pruned = []
    monkeypatch.setattr(w.queue, "prune", pruned.append)
    ticks = iter([0, 10, watch.PRUNE_EVERY + 10, watch.PRUNE_EVERY + 10])
    with pytest.raises(StopLoop):
        watch.loop(
            w,
            interval=60,
            keep=123,
            renew=lambda: renewals.append(1),
            after_poll=lambda: woken.append(1),
            sleep=sleep,
            clock=lambda: next(ticks),
        )
    out = capsys.readouterr().out
    assert "poll failed: GitHub GET" in out
    assert "EVENT ready #1" in out
    assert renewals == [1, 1]
    assert sleeps == [60, 60]
    assert pruned == [123]  # once, after PRUNE_EVERY
    assert woken == [1, 1]  # the lead is checked after every poll, failed or not


@pytest.mark.parametrize(
    ("values", "expected"),
    [({}, (60, 7 * 86400)), ({"watch.interval": "30", "watch.keepDays": "0.5"}, (30, 43200))],
)
def test_settings_come_from_agentconfig(monkeypatch, values, expected):
    monkeypatch.setattr(watch.config, "cfg", lambda key, default: values.get(key, default))
    assert watch.settings() == expected


@pytest.mark.parametrize("bad", ["0", "-1", "week", "nan"])
def test_settings_must_be_positive_numbers(monkeypatch, bad):
    monkeypatch.setattr(
        watch.config, "cfg", lambda key, default: bad if key == "watch.keepDays" else default
    )
    with pytest.raises(AgtError, match="watch.keepDays must be a positive number"):
        watch.settings()


# ------------------------------------------------------------------- pull requests

SHA, SHA2 = "a" * 40, "b" * 40


def pull(n, sha=SHA, draft=False):
    return {"number": n, "head": {"sha": sha}, "draft": draft, "html_url": f"u/{n}"}


def review(rid, login, state="APPROVED", sha=SHA, at=T1):
    return {
        "id": rid,
        "user": {"login": login},
        "state": state,
        "commit_id": sha,
        "submitted_at": at,
        "html_url": f"r/{rid}",
    }


def run(name, status="completed", conclusion="success", rid=1):
    return {"id": rid, "name": name, "status": status, "conclusion": conclusion}


def on_pr(api, n, sha=SHA, reviews=(), runs=(), mergeable=True):
    api.on(f"GET /repos/o/r/pulls/{n}/reviews?per_page=100", Reply(body=list(reviews)))
    api.on(f"GET /repos/o/r/pulls/{n}", Reply(body={**pull(n, sha), "mergeable": mergeable}))
    api.on(
        f"GET /repos/o/r/commits/{sha}/check-runs?per_page=100",
        Reply(body={"total_count": len(runs), "check_runs": list(runs)}),
    )


def poll_prs(api, make, *pulls):
    api.replies[PULLS] = [Reply(body=list(pulls))]
    api.on(OPEN, Reply(body=[]))
    w = make()
    w.poll()
    return events.Queue("o/r").pending()


def test_a_pr_without_a_review_of_its_head_needs_one(api, make):
    on_pr(api, 12, reviews=[review(1, REVIEWER, sha=SHA2)])
    on_pr(api, 13, reviews=[review(2, REVIEWER, "CHANGES_REQUESTED")])
    on_pr(api, 14)
    on_pr(api, 15, reviews=[review(3, REVIEWER, "PENDING")])
    pending = poll_prs(api, make, pull(12), pull(13), pull(14, draft=True), pull(15))
    needed = [(e["number"], e["key"]) for e in pending if e["kind"] == "review-needed"]
    assert needed == [(12, f"review-needed:12:{SHA}"), (15, f"review-needed:15:{SHA}")]


def test_reviews_since_the_first_run_are_events(api, make):
    on_pr(
        api,
        12,
        reviews=[
            review(1, REVIEWER, "CHANGES_REQUESTED", at="2026-12-07T09:00:00Z"),  # before
            review(2, REVIEWER, "APPROVED", at=T1),
            review(3, ENGINEER, "COMMENTED", at=T1),  # the engineer's thread reply
            review(4, "mallory", "COMMENTED", at=T1),
        ],
    )
    pending = poll_prs(api, make, pull(12))
    got = [(e["key"], e["data"]["state"], e["data"]["author"]) for e in pending]
    got = [g for g in got if g[0].startswith("review:")]
    assert got == [("review:2", "approved", REVIEWER), ("review:4", "commented", "mallory")]


def test_the_owners_review_or_thread_reply_on_a_pr_is_feedback(api, make):
    bare = review(4, "o", "APPROVED", at=T1)
    with_body = {**review(5, "o", "APPROVED", at=T1), "body": "Also rename the flag."}
    on_pr(
        api,
        12,
        reviews=[
            review(1, REVIEWER, at=T1),
            review(2, "o", "COMMENTED", at=T1),  # a reply on the reviewer's suggestion
            review(3, "o", "CHANGES_REQUESTED", at=T1),
            bare,
            with_body,
        ],
    )
    pending = poll_prs(api, make, pull(12))
    got = [(e["kind"], e["key"]) for e in pending if e["kind"] in ("review", "owner-feedback")]
    assert got == [
        ("review", "review:1"),
        ("owner-feedback", "owner-feedback:review:2"),
        ("owner-feedback", "owner-feedback:review:3"),
        ("owner-feedback", "owner-feedback:review:5"),
    ]


def test_the_owners_comment_on_a_pr_is_feedback(api, make):
    w = first_poll(api, make, issue(4, "needs-owner", pr=True))
    api.on(since("issues", T0), Reply(body=[]))
    on_pull = {**comment(300, 12, "o", "do this"), "html_url": "https://github.com/o/r/pull/12#c"}
    escalated = {**comment(301, 4, "o", "B"), "html_url": "https://github.com/o/r/pull/4#c"}
    api.on(
        comments_since(T0),
        Reply(body=[on_pull, escalated, comment(302, 5, "o", "on an issue")]),
    )
    w.poll()
    assert [(e["kind"], e["key"]) for e in events.Queue("o/r").pending()] == [
        ("owner-feedback", "owner-feedback:comment:300"),
        ("owner-answered", "owner-answered:comment:301"),
    ]


def test_checks_done_when_every_run_on_the_head_has_completed(api, make):
    on_pr(api, 12, runs=[run("pr-checks / pr-size"), run("ci / test", conclusion="failure")])
    on_pr(api, 13, runs=[run("ci / test"), run("ci / lint", status="in_progress")])
    on_pr(api, 14)  # nothing has started yet
    pending = poll_prs(api, make, pull(12), pull(13), pull(14))
    done = [e for e in pending if e["kind"] == "checks-done"]
    assert [(e["number"], e["data"]["checks"]) for e in done] == [
        (12, {"pr-checks / pr-size": "success", "ci / test": "failure"})
    ]


def test_a_pr_that_conflicts_with_its_base_is_an_event(api, make):
    on_pr(api, 12, mergeable=False)
    on_pr(api, 13, mergeable=None)  # GitHub is still working it out: seen at a later poll
    on_pr(api, 14)
    on_pr(api, 15, mergeable=False)
    pending = poll_prs(api, make, pull(12), pull(13), pull(14), pull(15, draft=True))
    conflicts = [(e["number"], e["key"]) for e in pending if e["kind"] == "pr-conflict"]
    assert conflicts == [(12, f"pr-conflict:12:{SHA}")]


def handed_off(cid, sha, login=LEAD):
    body = f"<!-- agt:handoff {sha} -->\n@o **Ready for your merge decision:** ..."
    return {"id": cid, "node_id": f"IC_{cid}", "user": {"login": login}, "body": body}


def poll_again(api, w, *pulls):
    api.replies[PULLS] = [Reply(body=list(pulls))]
    api.on(since("issues", T0), Reply(body=[]))
    api.on(comments_since(T0), Reply(body=[]))
    w.poll()


HIDE = ["POST /graphql", "PATCH /repos/o/r/issues/comments/5"]


def test_a_handoff_for_a_head_the_pr_moved_past_is_hidden_as_outdated(api, make):
    on_pr(api, 12)
    on_pr(api, 13)
    poll_prs(api, make, pull(12), pull(13))  # first sight: heads recorded, no comments read
    w = make()
    assert w.cursor["heads"] == {"12": SHA, "13": SHA}
    on_pr(api, 12, sha=SHA2)  # #12's head moved (say, main merged in); #13's didn't
    on_pr(api, 13)
    api.on(
        "GET /repos/o/r/issues/12/comments?per_page=100",
        Reply(body=[handed_off(5, SHA), handed_off(6, SHA, login="mallory")]),
    )
    api.on("POST /graphql", Reply(body={"data": {"minimizeComment": {}}}))
    api.on("PATCH /repos/o/r/issues/comments/5", Reply(body={}))
    poll_again(api, w, pull(12, SHA2), pull(13))
    routes = routes_of(api)
    assert [r for r in routes if r in HIDE or "/comments?per_page" in r] == [
        "GET /repos/o/r/issues/12/comments?per_page=100",
        *HIDE,
    ]
    assert api.requests[routes.index("POST /graphql")]["body"]["variables"] == {"id": "IC_5"}
    patched = api.requests[routes.index(HIDE[1])]["body"]["body"]
    assert patched.startswith(f"<!-- agt:handoff-outdated {SHA} -->\n**Outdated:**")
    assert w.cursor["heads"] == {"12": SHA2, "13": SHA}


def test_a_failed_hide_is_tried_again_at_the_next_poll(api, make):
    on_pr(api, 12)
    poll_prs(api, make, pull(12))
    w = make()
    on_pr(api, 12, sha=SHA2)
    api.on("GET /repos/o/r/issues/12/comments?per_page=100", Reply(body=[handed_off(5, SHA)]))
    api.on("POST /graphql", Reply(body={"data": None, "errors": [{"message": "no"}]}))
    with pytest.raises(github.GitHubError, match="no"):
        poll_again(api, w, pull(12, SHA2))
    assert w.cursor["heads"] == {"12": SHA}  # so the next poll sees the move again


def test_a_cursor_saved_before_pr_events_starts_reviews_from_now(api, make):
    w = first_poll(api, make)
    del w.cursor["reviews_from"]
    w._save()
    on_pr(api, 12, reviews=[review(1, REVIEWER, at="2026-12-08T09:00:00Z")])
    api.replies[PULLS] = [Reply(body=[pull(12)])]
    api.on(since("issues", T0), Reply(body=[]))
    api.on(comments_since(T0), Reply(body=[]))
    w = make()
    w.poll()
    assert w.cursor["reviews_from"] == T0
    assert kinds() == []  # the old review is neither replayed nor missing: #12 was reviewed


def test_a_pr_merged_or_closed_is_an_event(api, make):
    w = first_poll(api, make)
    merged = issue(12, updated=T1, pr=True, state="closed")
    merged["pull_request"] = {"merged_at": T1}
    closed = issue(13, updated=T1, pr=True, state="closed")
    closed["pull_request"] = {"merged_at": None}
    api.on(since("issues", T0), Reply(body=[merged, closed, issue(14, updated=T1, state="closed")]))
    api.on(comments_since(T0), Reply(body=[]))
    removed = []
    w.closed = removed.append
    w.poll()
    got = [(e["kind"], e["number"], e["data"]["merged"]) for e in events.Queue("o/r").pending()]
    assert got == [("pr-closed", 12, True), ("pr-closed", 13, False)]
    assert removed == [12, 13]  # their review worktrees
    api.on(since("issues", T1), Reply(body=[merged]))
    api.on(comments_since(T0), Reply(body=[]))
    w.poll()
    assert removed == [12, 13]  # once


REPO = "GET /repos/o/r"
MAIN = "GET /repos/o/r/commits/main"


def on_main(api, sha, runs):
    api.on(REPO, Reply(body={"default_branch": "main"}))
    api.on(MAIN, Reply(body={"sha": sha}))
    api.on(
        f"GET /repos/o/r/commits/{sha}/check-runs?per_page=100",
        Reply(body={"total_count": len(runs), "check_runs": list(runs)}),
    )


def poll_main(api, make, w=None):
    api.on(OPEN, Reply(body=[]))
    api.on(since("issues", T0), Reply(body=[]))
    api.on(comments_since(T0), Reply(body=[]))
    w = w or make()
    w.watch_base = True
    w.poll()
    return w


READY = "GET /repos/o/r/issues?state=open&labels=ready&per_page=100"


def poll_with_slots(api, make, slots, ready=()):
    api.on(OPEN, Reply(body=[]))
    api.on(since("issues", T0), Reply(body=[]))  # a later watcher starts from the cursor
    api.on(comments_since(T0), Reply(body=[]))
    api.on(READY, Reply(body=list(ready)))
    w = make()
    w.slots = lambda: slots
    w.poll()
    return w


def main_events():
    return [(e["kind"], e["key"]) for e in events.Queue("o/r").pending() if "main" in e["kind"]]


def test_a_failed_check_on_the_base_branch_is_an_event_once(api, make):
    on_main(api, SHA, [run("ci / test", conclusion="failure"), run("ci / lint")])
    w = poll_main(api, make)
    on_main(api, SHA2, [run("ci / test", conclusion="failure")])  # still red after a merge
    poll_main(api, make, w)
    assert main_events() == [("main-red", f"main-red:{SHA}")]
    red = events.Queue("o/r").pending()[0]
    assert red["data"]["failed"] == {"ci / test": "failure"}


def test_the_base_branch_green_again_is_an_event(api, make):
    on_main(api, SHA, [run("ci / test", conclusion="failure")])
    w = poll_main(api, make)
    on_main(api, SHA2, [run("ci / test")])
    poll_main(api, make, w)
    assert main_events() == [("main-red", f"main-red:{SHA}"), ("main-green", f"main-green:{SHA2}")]


def test_unfinished_or_passing_checks_on_the_base_are_no_event(api, make):
    on_main(
        api, SHA, [run("ci / test", status="in_progress"), run("ci / lint", conclusion="failure")]
    )
    w = poll_main(api, make)
    on_main(api, SHA2, [run("ci / test"), run("ci / lint", conclusion="skipped")])
    poll_main(api, make, w)
    assert main_events() == []


def test_a_free_engineer_slot_with_ready_work_waiting_is_an_event(api, make):
    ready = [issue(5, "ready"), issue(6, "ready", "in-progress:eng-1"), issue(8, "ready")]
    poll_with_slots(api, make, (1, 3), ready)
    got = [(e["kind"], e["key"], e["data"]["ready"]) for e in events.Queue("o/r").pending()]
    assert ("capacity", "capacity:3", [5, 8]) in got


def test_capacity_leaves_out_blocked_or_escalated_issues(api, make):
    """Launch refuses both, so they'd only wake the lead for nothing (sandbox run, gap 30)."""
    blocked = issue(6, "ready") | {"issue_dependencies_summary": {"blocked_by": 1}}
    unblocked = issue(8, "ready") | {"issue_dependencies_summary": {"blocked_by": 0}}
    ready = [issue(5, "ready", "needs-owner"), blocked, unblocked]
    poll_with_slots(api, make, (1, 3), ready)
    got = [(e["kind"], e["data"]["ready"]) for e in events.Queue("o/r").pending()]
    assert got == [("capacity", [8])]


def test_capacity_is_raised_once_until_the_next_launch(api, make):
    w = poll_with_slots(api, make, (1, 3), [issue(5, "ready")])
    api.on(since("issues", T0), Reply(body=[]))
    api.on(comments_since(T0), Reply(body=[]))
    api.on(READY, Reply(body=[issue(5, "ready")]))
    w.poll()
    assert [k for k, _ in kinds()].count("capacity") == 1


def test_no_free_slot_or_no_ready_work_is_no_event(api, make):
    poll_with_slots(api, make, (0, 3))
    assert READY not in [r["route"] for r in api.requests]  # not even asked
    poll_with_slots(api, make, (2, 3), [issue(6, "ready", "in-progress:eng-1")])
    assert "capacity" not in [k for k, _ in kinds()]


def test_slots_count_live_engineer_sessions_against_the_limit(monkeypatch):
    monkeypatch.setattr(watch.config, "cfg", lambda key, default: "3")
    entries = [
        {"role": "engineer", "pid": 1},
        {"role": "engineer", "pid": 2},
        {"role": "reviewer", "pid": 3, "program": "codex"},
    ]
    monkeypatch.setattr(watch.launch.Launches, "entries", lambda self: entries)
    launches = watch.launch.Launches("o/r", alive=lambda pid, program: pid in (1, 3))
    assert watch.engineer_slots("o/r", launches) == (2, 3)  # the live reviewer isn't counted
    (state.repo_dir("o/r") / state.PAUSE_FLAG).touch()
    assert watch.engineer_slots("o/r", launches) == (0, 3)
