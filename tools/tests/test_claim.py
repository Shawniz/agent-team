"""agt claim / agt release: the claim lock on an issue (SPEC 7.2)."""

import pytest
from fakeapi import Reply

from agt import claim, github
from agt.errors import AgtError

ISSUE = "GET /repos/o/r/issues/7"
ADD = "POST /repos/o/r/issues/7/labels"
LABEL = "GET /repos/o/r/labels/in-progress%3Aeng-1"
CREATE = "POST /repos/o/r/labels"


def labels(*names):
    return [{"name": n} for n in names]


@pytest.fixture
def gh(api):
    return github.GitHub("t", api_url=api.url, sleep=lambda s: None)


def routes(api):
    return [r["route"] for r in api.requests]


EVENTS = "GET /repos/o/r/issues/7/events?per_page=100"
DELETE = "DELETE /repos/o/r/issues/7/labels/in-progress%3Aeng-1"


def no_wait(seconds):
    pass


def labelled(event_id, name):
    return {"id": event_id, "event": "labeled", "label": {"name": name}}


def test_claims_an_unclaimed_issue(api, gh, capsys):
    waits = []
    api.on(ISSUE, Reply(body={"labels": labels("ready")}))
    api.on(LABEL, Reply(body={"name": "in-progress:eng-1"}))
    api.on(ADD, Reply(body=labels("ready", "in-progress:eng-1")))
    api.on(ISSUE, Reply(body={"labels": labels("ready", "in-progress:eng-1")}))
    assert claim.claim(gh, "o/r", 7, "eng-1", sleep=waits.append) == 0
    assert capsys.readouterr().out == "CLAIMED: o/r#7 by eng-1\n"
    add = next(r for r in api.requests if r["route"] == ADD)
    assert add["body"] == {"labels": ["in-progress:eng-1"]}
    assert waits == [claim.SETTLE]
    assert routes(api) == [ISSUE, LABEL, ADD, ISSUE]


def test_creates_the_label_when_the_repo_lacks_it(api, gh):
    api.on(ISSUE, Reply(body={"labels": []}))
    api.on(CREATE, Reply(201, {"name": "in-progress:eng-1"}))
    api.on(ADD, Reply(body=labels("in-progress:eng-1")))
    api.on(ISSUE, Reply(body={"labels": labels("in-progress:eng-1")}))
    assert claim.claim(gh, "o/r", 7, "eng-1", sleep=no_wait) == 0
    create = next(r for r in api.requests if r["route"] == CREATE)
    assert create["body"]["name"] == "in-progress:eng-1"


def test_refuses_an_issue_claimed_by_another_engineer(api, gh, capsys):
    api.on(ISSUE, Reply(body={"labels": labels("ready", "In-Progress:eng-2")}))
    assert claim.claim(gh, "o/r", 7, "eng-1") == 1
    assert capsys.readouterr().out == "REFUSED: o/r#7 is already claimed by eng-2\n"
    assert routes(api) == [ISSUE]


def test_claiming_again_as_the_same_engineer_is_a_no_op(api, gh, capsys):
    api.on(ISSUE, Reply(body={"labels": labels("in-progress:eng-1")}))
    assert claim.claim(gh, "o/r", 7, "eng-1") == 0
    assert capsys.readouterr().out == "CLAIMED: o/r#7 by eng-1 (already)\n"
    assert routes(api) == [ISSUE]


def race(api, *, events):
    """Both claims show after the settle; the add's own reply showed only ours."""
    api.on(ISSUE, Reply(body={"labels": []}))
    api.on(LABEL, Reply(body={"name": "in-progress:eng-1"}))
    api.on(ADD, Reply(body=labels("in-progress:eng-1")))
    api.on(ISSUE, Reply(body={"labels": labels("in-progress:eng-2", "in-progress:eng-1")}))
    api.on(EVENTS, Reply(body=events))


def test_a_race_lost_takes_its_own_label_back_off(api, gh, capsys):
    race(api, events=[labelled(10, "in-progress:eng-2"), labelled(11, "in-progress:eng-1")])
    api.on(DELETE, Reply(body=[]))
    assert claim.claim(gh, "o/r", 7, "eng-1", sleep=no_wait) == 1
    assert capsys.readouterr().out == "REFUSED: o/r#7 is already claimed by eng-2\n"
    assert routes(api)[-1] == DELETE


def test_a_race_won_keeps_the_claim(api, gh, capsys):
    """An older, removed claim by eng-1 doesn't count: its latest labeled event does."""
    race(
        api,
        events=[
            labelled(5, "in-progress:eng-2"),
            labelled(9, "in-progress:eng-1"),
            labelled(12, "in-progress:eng-2"),
        ],
    )
    assert claim.claim(gh, "o/r", 7, "eng-1", sleep=no_wait) == 0
    assert capsys.readouterr().out == "CLAIMED: o/r#7 by eng-1\n"
    assert DELETE not in routes(api)


def test_a_race_without_events_yet_is_an_error(api, gh):
    race(api, events=[labelled(11, "in-progress:eng-1")])
    with pytest.raises(AgtError, match="no labeled event for in-progress:eng-2"):
        claim.claim(gh, "o/r", 7, "eng-1", sleep=no_wait)


def test_our_label_missing_after_the_add_is_an_error(api, gh):
    api.on(ISSUE, Reply(body={"labels": []}))
    api.on(LABEL, Reply(body={"name": "in-progress:eng-1"}))
    api.on(ADD, Reply(body=labels("in-progress:eng-1")))
    api.on(ISSUE, Reply(body={"labels": []}))
    with pytest.raises(AgtError, match="not on o/r#7 after adding it"):
        claim.claim(gh, "o/r", 7, "eng-1", sleep=no_wait)


def test_a_pull_request_cannot_be_claimed(api, gh):
    api.on(ISSUE, Reply(body={"labels": [], "pull_request": {}}))
    with pytest.raises(AgtError, match="is a pull request"):
        claim.claim(gh, "o/r", 7, "eng-1")


def test_a_closed_issue_cannot_be_claimed(api, gh):
    api.on(ISSUE, Reply(body={"labels": [], "state": "closed"}))
    with pytest.raises(AgtError, match="is closed"):
        claim.claim(gh, "o/r", 7, "eng-1")


@pytest.mark.parametrize("name", ["", "Eng", "eng 1", "eng:1", "-eng", "a" * 41])
def test_engineer_names_are_label_safe(name):
    with pytest.raises(AgtError, match="engineer name") as e:
        claim.check_engineer(name)
    assert e.value.code == 2


def test_release_removes_every_claim(api, gh, capsys):
    api.on(ISSUE, Reply(body={"labels": labels("ready", "in-progress:eng-1")}))
    api.on(DELETE, Reply(body=[]))
    assert claim.release(gh, "o/r", 7) == 0
    assert capsys.readouterr().out == "RELEASED: o/r#7 (was eng-1)\n"


def test_release_of_an_unclaimed_issue_is_a_no_op(api, gh, capsys):
    api.on(ISSUE, Reply(body={"labels": labels("ready")}))
    assert claim.release(gh, "o/r", 7) == 0
    assert capsys.readouterr().out == "RELEASED: o/r#7 was not claimed\n"
    assert routes(api) == [ISSUE]


def test_release_tolerates_a_label_already_gone(api, gh):
    api.on(ISSUE, Reply(body={"labels": labels("in-progress:eng-1")}))
    api.on(DELETE, Reply(404, {}))
    assert claim.release(gh, "o/r", 7) == 0


def test_cli_parses_issue_and_engineer(monkeypatch):
    seen = {}
    monkeypatch.setattr(claim.github, "token", lambda: "t")
    monkeypatch.setattr(
        claim, "claim", lambda gh, repo, n, eng, **kw: seen.update(a=(repo, n, eng))
    )
    monkeypatch.setattr(claim, "release", lambda gh, repo, n: seen.update(b=(repo, n)))
    claim.main(["o/r#7", "eng-1"])
    claim.release_main(["o/r#8"])
    assert seen == {"a": ("o/r", 7, "eng-1"), "b": ("o/r", 8)}
