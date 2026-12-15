"""agt handoff: the merge-ready summary, its check, and posting it (SPEC 8)."""

import pytest
from fakeapi import Reply

from agt import github, handoff
from agt.errors import AgtError

SHA = "a" * 40
OLD = "b" * 40
PR = "GET /repos/o/r/pulls/9"
REVIEWS = "GET /repos/o/r/pulls/9/reviews?per_page=100"
COMMENTS = "GET /repos/o/r/issues/9/comments?per_page=100"
RULES = "GET /repos/o/r/rules/branches/main?per_page=100"
RUNS = f"GET /repos/o/r/commits/{SHA}/check-runs?per_page=100"
STATUS = f"GET /repos/o/r/commits/{SHA}/status"
FINDINGS = "GET /repos/o/r/pulls/9/comments?per_page=100"
LEAD = "agt-lead[bot]"

BODY = """**Summary:** Fix the thing.

Closes #7

**Acceptance criteria:**
- [x] Empty input is rejected (`test_rejects_empty`)
- [x] Errors name the field (`test_error_names_field`)

**Design:** the obvious one.
"""


@pytest.fixture
def gh(api):
    return github.GitHub("t", api_url=api.url, sleep=lambda s: None)


def pr(body=BODY, **extra):
    return {
        "title": "Fix the thing",
        "html_url": "https://github.com/o/r/pull/9",
        "state": "open",
        "draft": False,
        "body": body,
        "head": {"sha": SHA},
        "base": {"ref": "main"},
    } | extra


def review(state, sha=SHA, rid=1):
    return {"id": rid, "state": state, "commit_id": sha}


def verdict(sha, text, cid=1):
    return {"id": cid, "body": f"Review of {sha}: {text}"}


def required(*names):
    return [
        {"type": "pull_request", "parameters": {}},
        {
            "type": "required_status_checks",
            "parameters": {"required_status_checks": [{"context": n} for n in names]},
        },
    ]


def run(name, status="completed", conclusion="success", rid=1):
    return {"id": rid, "name": name, "status": status, "conclusion": conclusion}


def finding(cid, body, sha=SHA, reply_to=None):
    url = f"https://github.com/o/r/pull/9#discussion_r{cid}"
    found = {"id": cid, "path": "a.py", "body": body, "original_commit_id": sha, "html_url": url}
    return found | ({"in_reply_to_id": reply_to} if reply_to else {})


SUGGESTED = [
    finding(10, "**suggestion:** Pin the clock.\nA minute's pause flips 59m to 1h."),
    finding(11, "**suggestion:** Older round, answered.", sha=OLD),
    finding(12, "**suggestion:** not this one: a reply", reply_to=10),
    finding(13, "Looks fine here."),
]


def serve(
    api,
    *,
    the_pr=None,
    reviews=None,
    comments=None,
    rules=None,
    runs=None,
    statuses=(),
    findings=SUGGESTED,
    base_runs=(),
):
    api.on(PR, Reply(body=the_pr or pr()))
    api.on(FINDINGS, Reply(body=list(findings)))
    api.on(REVIEWS, Reply(body=[review("APPROVED")] if reviews is None else reviews))
    if comments is None:
        comments = [
            verdict(OLD, "changes-requested, 1 blocking, 0 suggestions (round 1 of 2).", 1),
            {"id": 2, "body": "Fixed in abc."},
            verdict(SHA, "approve, 0 blocking, 1 suggestions (round 2 of 2).", 3),
        ]
    api.on(COMMENTS, Reply(body=comments))
    api.on(RULES, Reply(body=required("checks", "size") if rules is None else rules))
    if runs is None:
        runs = [run("checks"), run("size", rid=2)]
    api.on(RUNS, Reply(body={"total_count": len(runs), "check_runs": runs}))
    api.on(STATUS, Reply(body={"statuses": list(statuses)}))
    api.on(
        "GET /repos/o/r/commits/main/check-runs?per_page=100",
        Reply(body={"total_count": len(base_runs), "check_runs": list(base_runs)}),
    )


def test_a_merge_ready_pr_has_a_full_summary_and_no_problems(api, gh):
    serve(api)
    s = handoff.gather(gh, "o/r", 9)
    assert s.problems() == []
    assert (s.title, s.url, s.sha) == ("Fix the thing", "https://github.com/o/r/pull/9", SHA)
    assert s.issues == ["o/r#7"]
    assert s.verdict == "approve, 0 blocking, 1 suggestions (round 2 of 2)."
    assert s.rounds == 2
    assert s.suggestions == [
        ("a.py", "https://github.com/o/r/pull/9#discussion_r10", "Pin the clock.")
    ]
    assert s.checks == [handoff.Check("checks", "success"), handoff.Check("size", "success")]
    assert s.criteria == [
        (True, "Empty input is rejected (`test_rejects_empty`)"),
        (True, "Errors name the field (`test_error_names_field`)"),
    ]


def test_an_approval_on_an_older_sha_is_not_enough(api, gh):
    serve(
        api,
        reviews=[review("APPROVED", OLD)],
        comments=[verdict(OLD, "approve, 0 blocking, 0 suggestions (round 1 of 2).")],
    )
    problems = handoff.gather(gh, "o/r", 9).problems()
    assert f"no approving review on the head SHA {SHA}" in problems
    assert f"no reviewer verdict on the head SHA {SHA}" in problems


def test_changes_requested_after_an_approval_on_the_same_sha_wins(api, gh):
    serve(
        api,
        reviews=[
            review("APPROVED", rid=1),
            review("COMMENTED", rid=2),
            review("CHANGES_REQUESTED", rid=3),
        ],
    )
    assert f"no approving review on the head SHA {SHA}" in handoff.gather(gh, "o/r", 9).problems()


def test_a_chat_only_verdict_is_a_problem(api, gh):
    line = (
        "approve, 0 blocking, 0 suggestions (round 1 of 2)."
        " Approval not eligible; verdict is chat-only."
    )
    serve(api, comments=[verdict(SHA, line)])
    assert handoff.gather(gh, "o/r", 9).problems() == [
        f"the verdict on {SHA} is not an approve: {line}"
    ]


def test_each_required_check_must_be_green(api, gh):
    serve(
        api,
        rules=required("checks", "size", "lint", "legacy"),
        runs=[
            run("checks", conclusion="failure", rid=5),
            run("size", status="in_progress", conclusion=None, rid=2),
            run("checks", conclusion="success", rid=1),  # older run of the same check
        ],
        statuses=[{"context": "legacy", "state": "success"}],
    )
    s = handoff.gather(gh, "o/r", 9)
    assert s.checks == [
        handoff.Check("checks", "failure"),
        handoff.Check("size", "pending"),
        handoff.Check("lint", "missing"),
        handoff.Check("legacy", "success"),
    ]
    assert s.problems() == [
        "required check checks: failure",
        "required check size: pending",
        "required check lint: missing",
    ]


def test_skipped_and_neutral_checks_pass_as_github_counts_them(api, gh):
    serve(api, runs=[run("checks", conclusion="skipped"), run("size", conclusion="neutral", rid=2)])
    assert handoff.gather(gh, "o/r", 9).problems() == []


def test_no_required_checks_on_the_base_branch_is_a_problem(api, gh):
    serve(api, rules=[{"type": "pull_request", "parameters": {}}])
    assert handoff.gather(gh, "o/r", 9).problems() == ["no required checks on main"]


def test_unticked_or_missing_criteria_are_problems(api, gh):
    serve(api, the_pr=pr(BODY.replace("- [x] Errors", "- [ ] Errors")))
    assert handoff.gather(gh, "o/r", 9).problems() == [
        "acceptance criterion not ticked: Errors name the field (`test_error_names_field`)"
    ]
    api.requests.clear()
    serve(api, the_pr=pr("Closes #7\n\nNo criteria here."))
    assert handoff.gather(gh, "o/r", 9).problems() == ["no acceptance criteria in the PR body"]


def test_criteria_under_a_heading_stop_at_the_next_section(api, gh):
    body = "Closes #7\n\n## Acceptance criteria\n- [x] One\n* [X] Two\n\n## Design\n- [ ] not one\n"
    serve(api, the_pr=pr(body))
    assert handoff.gather(gh, "o/r", 9).criteria == [(True, "One"), (True, "Two")]


def test_a_bold_label_with_text_after_it_ends_the_criteria(api, gh):
    serve(api, the_pr=pr(BODY + "- [ ] a design note, not a criterion\n"))
    assert len(handoff.gather(gh, "o/r", 9).criteria) == 2


def test_a_closed_draft_pr_without_an_issue_lists_each_problem(api, gh):
    serve(api, the_pr=pr(BODY.replace("Closes #7", ""), state="closed", draft=True))
    assert handoff.gather(gh, "o/r", 9).problems()[:3] == [
        "the PR is closed",
        "the PR is a draft",
        "the PR links no issue it closes",
    ]


POST = "POST /repos/o/r/issues/9/comments"
GRAPHQL = "POST /graphql"


def handoff_run(gh, banners, decision="none"):
    return handoff.handoff(
        gh, "o/r", 9, decision, lead=LEAD, banner=lambda t, m: banners.append((t, m))
    )


def test_posts_the_summary_once_and_shows_a_banner(api, gh, capsys):
    serve(api)
    api.on(POST, Reply(201, {"html_url": "https://github.com/o/r/pull/9#issuecomment-5"}))
    banners = []
    assert handoff_run(gh, banners, "Adds a paid API key (test 2, answered: #7)") == 0
    assert api.requests[-1]["route"] == POST
    assert api.requests[-1]["body"]["body"] == (
        f"<!-- agt:handoff {SHA} -->\n"
        "@o **Ready for your merge decision:** [Fix the thing](https://github.com/o/r/pull/9)"
        f" at head `{SHA}`\n\n"
        "- **Closes:** o/r#7\n"
        "- **Review:** approve, 0 blocking, 1 suggestions (round 2 of 2)."
        f" SHA reviewed: `{SHA}`. Rounds taken: 2.\n"
        "- **Required checks:**\n"
        "  - checks: success\n"
        "  - size: success\n"
        "- **Acceptance criteria** (covering tests in each line):\n"
        "  - [x] Empty input is rejected (`test_rejects_empty`)\n"
        "  - [x] Errors name the field (`test_error_names_field`)\n"
        "- **Open suggestions** (reply on one to have it done; merging leaves it):\n"
        "  - [a.py](https://github.com/o/r/pull/9#discussion_r10): Pin the clock.\n"
        "- **Owner decisions (answered):** Adds a paid API key (test 2, answered: #7)"
    )
    assert capsys.readouterr().out == (
        f"HANDED OFF: o/r#9 at {SHA}\nhttps://github.com/o/r/pull/9#issuecomment-5\n"
    )
    assert banners == [("agt: o/r#9 ready to merge", "Fix the thing")]


def test_no_open_suggestions_says_none(api, gh):
    serve(api, findings=[])
    s = handoff.gather(gh, "o/r", 9)
    assert "- **Open suggestions:** none\n" in handoff.comment(s, "none")


def test_a_pr_that_is_not_ready_is_refused_without_posting(api, gh, capsys):
    serve(api, runs=[run("checks", conclusion="failure"), run("size", rid=2)])
    banners = []
    assert handoff_run(gh, banners) == 1
    assert capsys.readouterr().out == "NOT READY: o/r#9\n- required check checks: failure\n"
    assert POST not in [r["route"] for r in api.requests]
    assert banners == []


def test_the_same_sha_is_handed_off_only_once(api, gh, capsys):
    earlier = {
        "id": 4,
        "body": f"<!-- agt:handoff {SHA} -->\n@o **Ready ...",
        "html_url": "https://github.com/o/r/pull/9#issuecomment-4",
    }
    serve(
        api,
        comments=[verdict(SHA, "approve, 0 blocking, 0 suggestions (round 1 of 2)."), earlier],
    )
    banners = []
    assert handoff_run(gh, banners) == 0
    assert capsys.readouterr().out == (
        f"HANDED OFF: o/r#9 at {SHA} (already)\nhttps://github.com/o/r/pull/9#issuecomment-4\n"
    )
    assert POST not in [r["route"] for r in api.requests]
    assert banners == []


def handed_off(cid, sha, login=LEAD):
    body = f"<!-- agt:handoff {sha} -->\n@o **Ready for your merge decision:** ..."
    return {"id": cid, "node_id": f"IC_{cid}", "user": {"login": login}, "body": body}


def test_a_handoff_of_an_older_sha_does_not_count_and_is_hidden_as_outdated(api, gh):
    older = handed_off(4, OLD)
    forged = handed_off(6, OLD, login="mallory")  # not the lead's: left alone
    approve = verdict(SHA, "approve, 0 blocking, 0 suggestions (round 1 of 2).")
    serve(api, comments=[approve, older, forged])
    api.on(GRAPHQL, Reply(body={"data": {"minimizeComment": {}}}))
    api.on("PATCH /repos/o/r/issues/comments/4", Reply(body={}))
    api.on(POST, Reply(201, {"html_url": "y"}))
    assert handoff_run(gh, []) == 0
    routes = [r["route"] for r in api.requests]
    assert routes[-3:] == [GRAPHQL, "PATCH /repos/o/r/issues/comments/4", POST]
    minimize = api.requests[-3]["body"]
    assert minimize["variables"] == {"id": "IC_4"}
    assert "classifier: OUTDATED" in minimize["query"]
    assert api.requests[-2]["body"]["body"] == (
        f"<!-- agt:handoff-outdated {OLD} -->\n"
        f"**Outdated:** this handoff was for `{OLD}`; the head is now `{SHA}`. "
        "Don't merge on it: wait for a handoff of the new head.\n\n"
        "@o **Ready for your merge decision:** ..."
    )


def test_hidden_handoffs_are_not_hidden_again(api, gh):
    hidden = {**handed_off(4, OLD), "body": f"<!-- agt:handoff-outdated {OLD} -->\n..."}
    assert handoff.outdated([hidden, handed_off(5, SHA)], SHA) == []


def test_a_failed_minimize_leaves_the_handoff_unedited(api, gh):
    errors = [{"message": "Resource not accessible by integration"}]
    api.on(GRAPHQL, Reply(body={"data": None, "errors": errors}))
    with pytest.raises(github.GitHubError, match="Resource not accessible"):
        handoff.hide(gh, "o/r", handed_off(4, OLD), SHA)
    assert [r["route"] for r in api.requests] == [GRAPHQL]


def test_a_failed_banner_fails_after_posting(api, gh):
    serve(api)
    api.on(POST, Reply(201, {"html_url": "y"}))

    def broken(title, msg):
        raise AgtError("notification failed: no")

    with pytest.raises(AgtError, match="handoff posted on o/r#9, but notification"):
        handoff.handoff(gh, "o/r", 9, lead=LEAD, banner=broken)
    assert api.requests[-1]["route"] == POST


def test_a_blank_owner_decision_is_refused(api, gh):
    with pytest.raises(AgtError, match="--owner-decision is empty"):
        handoff_run(gh, [], " ")
    assert api.requests == []


def test_a_red_base_branch_holds_the_handoff(api, gh):
    serve(api, base_runs=[run("ci", conclusion="failure"), run("lint", status="in_progress")])
    s = handoff.gather(gh, "o/r", 9)
    assert "main is red (ci: failure): fix it before handing off" in s.problems()


@pytest.mark.parametrize("label", ["needs-owner", "needs-owner-merge"])
def test_an_open_escalation_holds_the_handoff(api, gh, label):
    serve(api, the_pr=pr(labels=[{"name": label}]))
    s = handoff.gather(gh, "o/r", 9)
    assert f"waiting on the owner ({label}): answer it before handing off" in s.problems()


def test_an_update_after_approval_is_not_counted_as_a_round(api, gh):
    serve(
        api,
        comments=[
            verdict(OLD, "approve, 0 blocking, 0 suggestions (round 1 of 2).", 1),
            verdict(
                SHA, f"update of {OLD[:7]}, approve, 0 blocking, 0 suggestions (round 1 of 2).", 2
            ),
        ],
    )
    s = handoff.gather(gh, "o/r", 9)
    assert s.rounds == 1
    assert s.verdict.startswith(f"update of {OLD[:7]}, approve")
    assert not [p for p in s.problems() if "verdict" in p]  # an update approval hands off


def test_an_update_that_requests_changes_is_not_an_approve(api, gh):
    serve(
        api,
        comments=[
            verdict(OLD, "approve, 0 blocking, 0 suggestions (round 1 of 2).", 1),
            verdict(SHA, f"update of {OLD[:7]}, changes-requested, 1 blocking (round 1 of 2).", 2),
        ],
    )
    s = handoff.gather(gh, "o/r", 9)
    assert f"the verdict on {SHA} is not an approve: update of" in " ".join(s.problems())
