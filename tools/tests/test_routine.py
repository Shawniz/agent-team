"""agt routine: is an issue's work routine (SPEC 4.4)? Labelled ready, within budget,
no protected paths, no dependency files."""

import pytest
from fakeapi import Reply

from agt import github, gitutil, routine

SIZE = (
    "## Size estimate\n~180 lines (tests included): src/app.py 120, tests/test_app.py 60. "
    "Anchored to: #12 (200 lines).\n"
)


def issue(labels=("ready",), body=SIZE) -> dict:
    return {"number": 7, "labels": [{"name": n} for n in labels], "body": body}


def test_routine_issue_has_no_reasons(repo):
    assert routine.assess(issue(), None) == []


def test_planned_files_come_from_the_size_estimate(repo):
    assert routine.planned_files(SIZE) == ["src/app.py", "tests/test_app.py"]


def test_label_must_be_ready_in_any_case(repo):
    assert routine.assess(issue(labels=["Ready"]), None) == []
    assert routine.assess(issue(labels=["needs-info"]), None) == ["not labelled ready"]


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        (
            "## Size estimate\n~620 lines: a.py 620\n",
            "size estimate 620 lines is over the 500-line budget",
        ),
        ("## Problem\nx\n", "no size estimate with a total like '~180 lines'"),
        (None, "no size estimate with a total like '~180 lines'"),
    ],
)
def test_size_estimate_within_budget(repo, body, reason):
    assert reason in routine.assess(issue(body=body), ["a.py"])


def test_budget_comes_from_pr_max_lines(repo):
    (repo.main / ".agentconfig").write_text("[pr]\n\tmaxLines = 100\n")
    assert routine.assess(issue(), None) == ["size estimate 180 lines is over the 100-line budget"]


def test_explicit_paths_replace_the_estimate_files(repo):
    reasons = routine.assess(issue(), ["migrations/001.sql", "src/ok.py"])
    assert reasons == ["migrations/001.sql is protected (matches migrations/*)"]


def test_dependency_files_are_reported_once_as_dependencies(repo):
    reasons = routine.assess(issue(), ["pyproject.toml", "web/package.json"])
    assert reasons == [
        "pyproject.toml is a dependency file (the change may add dependencies)",
        "web/package.json is a dependency file (the change may add dependencies)",
    ]


def test_dependency_check_survives_a_custom_protected_list(repo):
    (repo.main / ".agentconfig").write_text("[protected]\n\tpath = secrets/*\n")
    reasons = routine.assess(issue(), ["uv.lock", "secrets/key.txt", "migrations/1.sql"])
    assert reasons == [
        "uv.lock is a dependency file (the change may add dependencies)",
        "secrets/key.txt is protected (matches secrets/*)",
    ]


def test_no_planned_files_is_not_routine(repo):
    body = "## Size estimate\n~180 lines\n"
    assert routine.assess(issue(body=body), None) == [
        "no planned files: pass --paths or name them in the size estimate"
    ]


def test_every_reason_is_listed(repo):
    body = "## Size estimate\n~900 lines: go.mod 1, infra/main.tf 899\n"
    assert routine.assess(issue(labels=[], body=body), None) == [
        "not labelled ready",
        "size estimate 900 lines is over the 500-line budget",
        "go.mod is a dependency file (the change may add dependencies)",
        "infra/main.tf is protected (matches infra/*)",
    ]


@pytest.fixture
def gh(api):
    return github.GitHub("t", api_url=api.url, sleep=lambda s: None)


def test_run_fetches_the_issue_and_reports(api, gh, repo, capsys):
    api.on("GET /repos/o/r/issues/7", Reply(body=issue()), Reply(body=issue(labels=[])))
    assert routine.run(gh, "o/r", 7, None) == 0
    assert capsys.readouterr().out == "ROUTINE: o/r#7\n"
    assert routine.run(gh, "o/r", 7, None) == 1
    assert capsys.readouterr().out == "NOT ROUTINE: o/r#7: not labelled ready\n"


def test_pull_requests_are_not_issues(api, gh, repo):
    api.on("GET /repos/o/r/issues/7", Reply(body={**issue(), "pull_request": {}}))
    with pytest.raises(routine.AgtError, match="o/r#7 is a pull request, not an issue"):
        routine.run(gh, "o/r", 7, None)


@pytest.mark.parametrize("arg", ["x", "o/r#", "#7", "o#7"])
def test_bad_issue_argument_is_a_usage_error(run_tool, repo, arg):
    r = run_tool("agt", "routine", arg)
    assert r.returncode == 2
    assert "issue must be a number or owner/name#number" in r.stderr


def test_repo_comes_from_the_origin_remote(repo):
    assert gitutil.issue_ref("o/r#7") == ("o/r", 7)
    repo.git("remote", "set-url", "origin", "git@github.com:acme/widgets.git")
    assert gitutil.issue_ref("7") == ("acme/widgets", 7)
