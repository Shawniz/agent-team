"""agt handoff, part 1: gathering the merge-ready summary and checking it (SPEC 8)."""

import pytest
from fakeapi import Reply

from agt import github, handoff

SHA = "a" * 40
OLD = "b" * 40
PR = "GET /repos/o/r/pulls/9"
REVIEWS = "GET /repos/o/r/pulls/9/reviews?per_page=100"
COMMENTS = "GET /repos/o/r/issues/9/comments?per_page=100"
RULES = "GET /repos/o/r/rules/branches/main?per_page=100"
RUNS = f"GET /repos/o/r/commits/{SHA}/check-runs?per_page=100"
STATUS = f"GET /repos/o/r/commits/{SHA}/status"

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


def serve(api, *, the_pr=None, reviews=None, comments=None, rules=None, runs=None, statuses=()):
    api.on(PR, Reply(body=the_pr or pr()))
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


def test_a_merge_ready_pr_has_a_full_summary_and_no_problems(api, gh):
    serve(api)
    s = handoff.gather(gh, "o/r", 9)
    assert s.problems() == []
    assert (s.title, s.url, s.sha) == ("Fix the thing", "https://github.com/o/r/pull/9", SHA)
    assert s.issues == ["o/r#7"]
    assert s.verdict == "approve, 0 blocking, 1 suggestions (round 2 of 2)."
    assert s.rounds == 2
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
