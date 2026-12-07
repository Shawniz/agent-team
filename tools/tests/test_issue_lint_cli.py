"""issue-lint as a command: arguments, exit codes, output, .agentconfig and gh."""

import json
from pathlib import Path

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
    r = run_tool("issue-lint", "--file", write(tmp_path / "d.md", body), "--type", "bug")
    assert r.returncode == 1
    lines = r.stdout.splitlines()
    assert lines[0].endswith("d.md (bug): NOT READY")
    assert "FAIL: missing section: 'Steps To Reproduce'" in lines
    assert "FAIL: section 'Related' is empty (write 'None' if there is nothing)" in lines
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


def test_issue_number_is_fetched_with_gh(run_tool, fake_gh, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    issue = {"title": "Profile save fails", "body": GOOD, "labels": [{"name": "Bug"}]}
    fake_gh(
        f"[ \"$*\" = 'issue view 7 --json title,body,labels' ] || exit 9\ncat <<'J'\n"
        f"{json.dumps(issue)}\nJ\n"
    )
    r = run_tool("issue-lint", "7")
    assert r.returncode == 1  # the Bug label makes it a bug, so repro sections are required
    assert r.stdout.splitlines()[0] == "#7 (bug): NOT READY"


def test_gh_failure_is_exit_2(run_tool, fake_gh, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    fake_gh("echo 'HTTP 404: Not Found' >&2\nexit 1\n")
    r = run_tool("issue-lint", "7")
    assert (r.returncode, r.stdout) == (2, "")
    assert r.stderr == "error: gh issue view 7 failed: HTTP 404: Not Found\n"
