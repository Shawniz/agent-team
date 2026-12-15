"""agt escalate: hand a decision to the owner (SPEC 4.3, 5.2)."""

import subprocess

import pytest
from fakeapi import Reply

from agt import escalate, github, notify
from agt.errors import AgtError

COMMENT = "POST /repos/o/r/issues/7/comments"
LABEL = "POST /repos/o/r/issues/7/labels"


@pytest.fixture
def gh(api):
    return github.GitHub("t", api_url=api.url, sleep=lambda s: None)


@pytest.fixture
def banners():
    return []


def run(gh, banners, **overrides):
    args = {
        "decision": "Add a migration that drops the legacy table?",
        "options": ["Drop it now", "Keep it until v2"],
        "recommend": "Keep it until v2: nothing reads it, but backups do.",
        "test": 1,
    } | overrides
    return escalate.escalate(
        gh, "o/r", 7, **args, banner=lambda title, msg: banners.append((title, msg))
    )


def ok(api):
    api.on(COMMENT, Reply(201, {"html_url": "https://github.com/o/r/issues/7#issuecomment-1"}))
    api.on(LABEL, Reply(body=[{"name": "needs-owner"}]))


def test_posts_the_structured_comment_then_adds_needs_owner(api, gh, banners, capsys):
    ok(api)
    assert run(gh, banners) == 0
    assert [r["route"] for r in api.requests] == [COMMENT, LABEL]
    body = api.requests[0]["body"]["body"]
    assert body == (
        "<!-- agt:escalation -->\n"
        "@o **Needs the owner** (escalation test 1: hard to undo)\n\n"
        "**Decision:** Add a migration that drops the legacy table?\n\n"
        "**Options:**\n"
        "1. Drop it now\n"
        "2. Keep it until v2\n\n"
        "**Recommendation:** Keep it until v2: nothing reads it, but backups do.\n\n"
        "To answer, comment here or remove `needs-owner`. The team carries on with other work"
        " meanwhile."
    )
    assert api.requests[1]["body"] == {"labels": ["needs-owner"]}
    assert capsys.readouterr().out == (
        "ESCALATED: o/r#7 needs the owner: Add a migration that drops the legacy table?\n"
        "https://github.com/o/r/issues/7#issuecomment-1\n"
    )


def test_a_merge_only_escalation_lets_the_work_go_on(api, gh, banners):
    """Only the merge waits: launches don't refuse this label (sandbox run, gap 29)."""
    ok(api)
    assert run(gh, banners, merge_only=True) == 0
    body = api.requests[0]["body"]["body"]
    assert body.endswith(
        "To answer, comment here or remove `needs-owner-merge`. Only the merge waits: work on"
        " this goes on meanwhile."
    )
    assert api.requests[1]["body"] == {"labels": ["needs-owner-merge"]}


def test_shows_a_banner_naming_the_item(api, gh, banners):
    ok(api)
    run(gh, banners)
    assert banners == [
        ("agt: o/r#7 needs you", "Add a migration that drops the legacy table?"),
    ]


def test_each_escalation_test_is_named(api, gh, banners):
    for n, name in escalate.TESTS.items():
        ok(api)
        run(gh, banners, test=n)
        assert f"(escalation test {n}: {name})" in api.requests[-2]["body"]["body"]


def test_one_option_is_not_a_decision(api, gh, banners):
    with pytest.raises(AgtError, match="at least two --options") as e:
        run(gh, banners, options=["Drop it now"])
    assert e.value.code == 2
    assert api.requests == []


def test_blank_text_is_refused(api, gh, banners):
    with pytest.raises(AgtError, match="--recommend is empty") as e:
        run(gh, banners, recommend="  ")
    assert e.value.code == 2
    assert api.requests == []


def test_a_failed_banner_fails_after_posting(api, gh):
    ok(api)

    def broken(title, msg):
        raise AgtError("notification failed: no")

    with pytest.raises(AgtError, match="escalation posted on o/r#7, but notification failed"):
        escalate.escalate(gh, "o/r", 7, "D?", ["a", "b"], "a", 2, banner=broken)
    assert [r["route"] for r in api.requests] == [COMMENT, LABEL]


def test_cli_rejects_an_unknown_test_number():
    with pytest.raises(SystemExit) as e:
        escalate.main(
            [
                "o/r#7",
                "--decision",
                "d",
                "--options",
                "a",
                "--options",
                "b",
                "--recommend",
                "a",
                "--test",
                "5",
            ]
        )
    assert e.value.code == 2


def test_banner_passes_text_as_arguments_not_script(monkeypatch):
    calls = []

    def fake_run(cmd, **kw):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    notify.banner('a "title"', "end tell")
    cmd = calls[0]
    assert cmd[0] == "osascript"
    assert cmd[-2:] == ['a "title"', "end tell"]
    assert all('"title"' not in part for part in cmd[:-2])


def test_banner_failure_is_an_error(monkeypatch):
    monkeypatch.setattr(
        subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, "", "denied")
    )
    with pytest.raises(AgtError, match="notification failed: denied"):
        notify.banner("t", "m")


def test_banner_without_osascript_is_an_error(monkeypatch):
    def missing(cmd, **kw):
        raise FileNotFoundError(cmd[0])

    monkeypatch.setattr(subprocess, "run", missing)
    with pytest.raises(AgtError, match="osascript not found"):
        notify.banner("t", "m")
