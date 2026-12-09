"""agt ask-lead: an engineer's comment that wakes the lead (SPEC 7.1)."""

import pytest
from fakeapi import Reply

from agt import ask_lead, github, watch
from agt.errors import AgtError

COMMENT = "POST /repos/o/r/issues/7/comments"


@pytest.fixture
def gh(api):
    return github.GitHub("t", api_url=api.url, sleep=lambda s: None)


def posted(api):
    api.on(COMMENT, Reply(201, {"html_url": "https://github.com/o/r/issues/7#issuecomment-1"}))


def test_the_comment_starts_with_the_watchers_marker(api, gh, capsys):
    posted(api)
    assert ask_lead.ask(gh, "o/r", 7, "Plan: add migrations/002.sql.\n") == 0
    body = api.requests[0]["body"]["body"]
    assert body == "**To the lead**\n\nPlan: add migrations/002.sql."
    assert body.startswith(watch.TO_LEAD)
    assert "ASKED: o/r#7" in capsys.readouterr().out


def test_a_body_that_already_has_the_marker_gets_it_once(api, gh):
    posted(api)
    ask_lead.ask(gh, "o/r", 7, "**To the lead**: plan below")
    assert api.requests[0]["body"]["body"] == "**To the lead**\n\nplan below"


def test_an_empty_message_posts_nothing(api, gh):
    with pytest.raises(AgtError, match="empty"):
        ask_lead.ask(gh, "o/r", 7, "  \n")
    assert api.requests == []


def test_the_body_can_come_from_a_file(api, gh, tmp_path, monkeypatch):
    posted(api)
    path = tmp_path / "plan.md"
    path.write_text("Plan in a file")
    monkeypatch.setattr(github, "token", lambda: "t")
    monkeypatch.setattr(github, "GitHub", lambda token: gh)
    assert ask_lead.main(["o/r#7", "--body-file", str(path)]) == 0
    assert api.requests[0]["body"]["body"] == "**To the lead**\n\nPlan in a file"
