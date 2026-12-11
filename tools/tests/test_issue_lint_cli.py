"""issue-lint as a command: arguments, exit codes, output, .agentconfig and gh."""

from pathlib import Path

import pytest
from fakeapi import Reply

from agt import github, issue_lint
from agt.errors import AgtError

GOOD = """\
# Profile save fails on emoji names

## Problem
Saving a profile with an emoji in the name returns a 500.

## Evidence
`app/profile/models.py:41` encodes the name as latin-1.

## Acceptance criteria
- [ ] Given a display name with emoji, when the user saves, then the name is stored unchanged.

## Out of scope
None

## Assumptions
None

## Open questions
None

## Size estimate
~240 lines

## Related
None found.
"""


def write(path: Path, text: str) -> str:
    path.write_text(text)
    return str(path)


def test_good_file_is_ready(run_tool, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    r = run_tool("issue-lint", "--file", write(tmp_path / "d.md", GOOD))
    assert (r.returncode, r.stdout) == (0, f"{tmp_path / 'd.md'} (feature): OK\n")


def test_bad_file_lists_each_failure(run_tool, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    body = GOOD.replace("None found.", "_No response_").replace("~240 lines", "small")
    body = body.replace("## Problem", "## Problem\n_No response_\n\n## Was the problem")
    r = run_tool("issue-lint", "--file", write(tmp_path / "d.md", body), "--type", "bug")
    assert r.returncode == 1
    lines = r.stdout.splitlines()
    assert lines[0].endswith("d.md (bug): NOT READY")
    assert "FAIL: missing section: 'Steps To Reproduce'" in lines
    assert "FAIL: section 'Problem' is empty" in lines
    assert "FAIL: Size estimate must state a total like '~180 lines'" in lines


def test_title_flag_overrides_heading(run_tool, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    r = run_tool("issue-lint", "--file", write(tmp_path / "d.md", GOOD), "--title", "x" * 80)
    assert "FAIL: title is 80 chars (max 72)" in r.stdout.splitlines()


def test_number_and_file_together_is_a_usage_error(run_tool, tmp_path):
    r = run_tool("issue-lint", "7", "--file", write(tmp_path / "d.md", GOOD))
    assert r.returncode == 2
    assert "give exactly one of" in r.stderr


def test_agentconfig_settings_apply(run_tool, repo):
    (repo.main / ".agentconfig").write_text(
        "[issue]\n\tmaxTitle = 10\n\tvagueWord = unchanged\n[pr]\n\tmaxLines = 200\n"
    )
    r = run_tool("issue-lint", "--file", write(repo.main / "d.md", GOOD))
    assert r.returncode == 1
    fails = r.stdout.splitlines()[1:]
    assert "FAIL: title is 33 chars (max 10)" in fails
    assert any("vague wording ['unchanged']" in f for f in fails)
    assert "FAIL: Size estimate 240 lines is over the 200-line PR budget; split the issue" in fails


@pytest.fixture
def api_client(api, monkeypatch):
    """Point the command's GitHub client at the fake API."""
    real = github.GitHub
    monkeypatch.setenv("GH_TOKEN", "t")
    monkeypatch.setattr(github, "GitHub", lambda t: real(t, api_url=api.url, sleep=lambda s: None))
    return api


def issue(body: str = GOOD, labels: tuple[str, ...] = ("Bug",)) -> dict:
    return {"title": "Profile save fails", "body": body, "labels": [{"name": n} for n in labels]}


def test_issue_number_is_fetched_from_github(api_client, repo, capsys):
    api_client.on("GET /repos/o/r/issues/7", Reply(body=issue()))
    assert issue_lint.main(["o/r#7"]) == 1  # the Bug label makes repro sections required
    assert capsys.readouterr().out.splitlines()[0] == "o/r#7 (bug): NOT READY"


def test_bare_number_is_in_the_origin_repo(api_client, repo, capsys):
    repo.git("remote", "set-url", "origin", "https://github.com/o/r.git")
    api_client.on("GET /repos/o/r/issues/7", Reply(body=issue(labels=())))
    assert issue_lint.main(["7"]) == 0
    assert capsys.readouterr().out == "#7 (feature): OK\n"


def test_github_failure_is_exit_2(api_client, repo):
    with pytest.raises(AgtError, match="GitHub GET /repos/o/r/issues/7: 404 Not Found") as e:
        issue_lint.main(["o/r#7"])
    assert e.value.code == 2


def test_pull_request_is_refused(api_client, repo):
    api_client.on("GET /repos/o/r/issues/7", Reply(body={**issue(), "pull_request": {}}))
    with pytest.raises(AgtError, match="o/r#7 is a pull request, not an issue"):
        issue_lint.main(["o/r#7"])


def test_apply_records_the_result_on_the_issue(api_client, repo, capsys):
    api_client.on("GET /repos/o/r/issues/7", Reply(body=issue(labels=())))
    api_client.on("GET /repos/o/r/issues/7/comments?per_page=100", Reply(body=[]))
    api_client.on("POST /repos/o/r/issues/7/labels", Reply(body=[]))
    assert issue_lint.main(["o/r#7", "--apply"]) == 0
    assert capsys.readouterr().out == "o/r#7 (feature): OK\nlabel ready: added\n"
    posted = [r for r in api_client.requests if r["route"] == "POST /repos/o/r/issues/7/labels"]
    assert [r["body"] for r in posted] == [{"labels": ["ready"]}]


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--file", "d.md", "--apply"], "--apply needs an issue number"),
        (["7", "--apply", "--stage", "draft"], "--apply checks the ready bar"),
    ],
)
def test_apply_usage_errors(run_tool, repo, args, message):
    r = run_tool("issue-lint", *args)
    assert r.returncode == 2
    assert message in r.stderr
