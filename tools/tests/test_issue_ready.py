"""issue-lint --apply: the `ready` label and one lint comment follow the lint result."""

import pytest
from fakeapi import Reply

from agt import github, issue_ready

ISSUE = "/repos/o/r/issues/7"
COMMENTS = f"GET {ISSUE}/comments?per_page=100"
OTHER = {"id": 1, "body": "looks good to me"}


@pytest.fixture
def gh(api):
    return github.GitHub("t", api_url=api.url, sleep=lambda s: None)


def writes(api) -> list[tuple[str, object]]:
    return [(r["route"], r["body"]) for r in api.requests if not r["route"].startswith("GET")]


def lint_comment(fails: list[str], id: int = 5) -> dict:
    return {"id": id, "body": issue_ready.comment_body(fails)}


def test_pass_adds_ready_and_posts_nothing(api, gh, capsys):
    api.on(COMMENTS, Reply(body=[OTHER]))
    api.on(f"POST {ISSUE}/labels", Reply(body=[{"name": "ready"}]))
    issue_ready.apply(gh, "o/r", 7, ["bug"], [])
    assert writes(api) == [(f"POST {ISSUE}/labels", {"labels": ["ready"]})]
    assert capsys.readouterr().out == "label ready: added\n"


def test_pass_with_ready_already_changes_nothing(api, gh, capsys):
    api.on(COMMENTS, Reply(body=[]))
    issue_ready.apply(gh, "o/r", 7, ["ready"], [])
    assert writes(api) == []
    assert capsys.readouterr().out == ""


def test_fail_removes_ready_and_posts_the_failures(api, gh, capsys):
    api.on(COMMENTS, Reply(body=[OTHER]))
    api.on(f"DELETE {ISSUE}/labels/ready", Reply(body=[]))
    api.on(f"POST {ISSUE}/comments", Reply(201, {"id": 9}))
    issue_ready.apply(gh, "o/r", 7, ["ready", "bug"], ["title is empty", "missing section"])
    body = issue_ready.comment_body(["title is empty", "missing section"])
    assert writes(api) == [
        (f"DELETE {ISSUE}/labels/ready", None),
        (f"POST {ISSUE}/comments", {"body": body}),
    ]
    assert body.startswith(issue_ready.MARKER + "\n")
    assert "\n- title is empty\n- missing section" in body
    assert capsys.readouterr().out == "label ready: removed\nlint comment: posted\n"


def test_fail_again_updates_the_one_comment(api, gh, capsys):
    api.on(COMMENTS, Reply(body=[OTHER, lint_comment(["title is empty"])]))
    api.on("PATCH /repos/o/r/issues/comments/5", Reply(body={}))
    issue_ready.apply(gh, "o/r", 7, [], ["missing section"])
    assert writes(api) == [
        (
            "PATCH /repos/o/r/issues/comments/5",
            {"body": issue_ready.comment_body(["missing section"])},
        )
    ]
    assert capsys.readouterr().out == "lint comment: updated\n"


def test_same_failures_leave_the_comment_alone(api, gh, capsys):
    api.on(COMMENTS, Reply(body=[lint_comment(["title is empty"])]))
    issue_ready.apply(gh, "o/r", 7, [], ["title is empty"])
    assert writes(api) == []
    assert capsys.readouterr().out == ""


def test_pass_after_fail_marks_the_comment_resolved(api, gh, capsys):
    api.on(COMMENTS, Reply(body=[lint_comment(["title is empty"])]))
    api.on(f"POST {ISSUE}/labels", Reply(body=[]))
    api.on("PATCH /repos/o/r/issues/comments/5", Reply(body={}))
    issue_ready.apply(gh, "o/r", 7, [], [])
    assert writes(api)[1] == (
        "PATCH /repos/o/r/issues/comments/5",
        {"body": issue_ready.comment_body([])},
    )
    assert "passes" in issue_ready.comment_body([])
    assert capsys.readouterr().out == "label ready: added\nlint comment: updated\n"
