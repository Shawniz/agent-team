"""agt pr-issue: a PR must link the issue it closes."""

import pytest
from fakeapi import Reply

from agt import github, pr_issue

PR = "GET /repos/o/r/pulls/12"


@pytest.fixture
def gh(api):
    return github.GitHub("t", api_url=api.url, sleep=lambda s: None)


@pytest.mark.parametrize(
    ("body", "refs"),
    [
        ("Closes #7", [("o/r", 7)]),
        ("fixes: #7 and resolved acme/x#3", [("o/r", 7), ("acme/x", 3)]),
        ("FIXED #7.", [("o/r", 7)]),
        ("See #7; relates to #8", []),
        ("Closes 7", []),
        ("encloses #7", []),
        ("", []),
    ],
)
def test_closing_references(body, refs):
    assert pr_issue.closing_refs(body, "o/r") == refs


def test_pr_closing_an_issue_passes(api, gh, capsys):
    api.on(PR, Reply(body={"body": "## Change\nCloses #7\n"}))
    api.on("GET /repos/o/r/issues/7", Reply(body={"number": 7}))
    assert pr_issue.run(gh, "o/r", 12) == 0
    assert capsys.readouterr().out == "OK: o/r#12 closes o/r#7\n"


def test_pr_without_a_closing_reference_fails(api, gh, capsys):
    api.on(PR, Reply(body={"body": None}))
    assert pr_issue.run(gh, "o/r", 12) == 1
    assert capsys.readouterr().out == (
        "FAIL: o/r#12 links no issue; add 'Closes #<issue>' to its description\n"
    )


def test_reference_to_a_pull_request_or_missing_issue_fails(api, gh, capsys):
    api.on(PR, Reply(body={"body": "Closes #7\nCloses #8\nCloses #9"}))
    api.on("GET /repos/o/r/issues/7", Reply(body={"number": 7, "pull_request": {}}))
    api.on("GET /repos/o/r/issues/9", Reply(body={"number": 9}))
    assert pr_issue.run(gh, "o/r", 12) == 1
    assert capsys.readouterr().out == (
        "FAIL: o/r#7 is a pull request, not an issue\n"
        "FAIL: o/r#8 not found\n"
        "OK: o/r#12 closes o/r#9\n"
    )


def test_other_github_errors_are_not_failures_of_the_pr(api, gh):
    api.on(PR, Reply(body={"body": "Closes #7"}))
    api.on("GET /repos/o/r/issues/7", Reply(403, {"message": "Forbidden"}))
    with pytest.raises(github.GitHubError, match="403"):
        pr_issue.run(gh, "o/r", 12)


def test_command_takes_owner_name_and_number(run_tool, repo):
    r = run_tool("agt", "pr-issue", "o/r#x")
    assert r.returncode == 2
    assert "issue must be a number or owner/name#number" not in r.stderr
    assert "pull request must be a number or owner/name#number" in r.stderr
