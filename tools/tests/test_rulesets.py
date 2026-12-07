"""agt setup's rulesets on the default branch (SPEC 9): created, kept in step, reported."""

import copy

import pytest
from fakeapi import Reply

from agt import github, rulesets

RS = "/repos/o/r/rulesets"
LIST = f"GET {RS}?per_page=100"
REVIEW, OWNER = rulesets.RULESETS


def as_github_returns(want: dict, rid: int) -> dict:
    """What GitHub sends back: our fields, plus ids and defaults it fills in."""
    have = copy.deepcopy(want) | {"id": rid, "source_type": "Repository"}
    for rule in have["rules"]:
        if rule["type"] == "pull_request":
            rule["parameters"] |= {"required_reviewers": [], "allowed_merge_methods": ["merge"]}
    return have


@pytest.fixture
def gh(api):
    return github.GitHub("t", api_url=api.url, sleep=lambda s: None)


def writes(api):
    return [(r["route"], r["body"]) for r in api.requests if not r["route"].startswith("GET")]


def test_missing_rulesets_are_created(api, gh, capsys):
    api.on(LIST, Reply(body=[]))
    api.on(f"POST {RS}", Reply(201, {}), Reply(201, {}))
    rulesets.ensure_rulesets(gh, "o/r")
    assert writes(api) == [(f"POST {RS}", REVIEW), (f"POST {RS}", OWNER)]
    assert capsys.readouterr().out == (
        "ruleset agt: review: created\nruleset agt: only the owner merges: created\n"
    )


def test_matching_rulesets_are_unchanged_despite_github_defaults(api, gh, capsys):
    listed = [as_github_returns(REVIEW, 1), as_github_returns(OWNER, 2)]
    api.on(LIST, Reply(body=[{k: r[k] for k in ("id", "name", "source_type")} for r in listed]))
    api.on(f"GET {RS}/1", Reply(body=listed[0]))
    api.on(f"GET {RS}/2", Reply(body=listed[1]))
    rulesets.ensure_rulesets(gh, "o/r")
    assert writes(api) == []
    assert capsys.readouterr().out.count(": unchanged\n") == 2


@pytest.mark.parametrize(
    "drift",
    [
        lambda r: r.update(enforcement="evaluate"),
        lambda r: r.update(bypass_actors=[{"actor_id": 1, "actor_type": "Integration"}]),
        lambda r: r["rules"].pop(0),
        lambda r: r["rules"].append({"type": "creation"}),
        lambda r: r["rules"][2]["parameters"].update(required_approving_review_count=0),
        lambda r: r["conditions"]["ref_name"].update(include=["refs/heads/dev"]),
    ],
)
def test_drifted_ruleset_is_put_back(api, gh, capsys, drift):
    have = as_github_returns(REVIEW, 1)
    drift(have)
    assert not rulesets.matches(have, REVIEW)
    api.on(LIST, Reply(body=[have, as_github_returns(OWNER, 2)]))
    api.on(f"GET {RS}/1", Reply(body=have))
    api.on(f"GET {RS}/2", Reply(body=as_github_returns(OWNER, 2)))
    api.on(f"PUT {RS}/1", Reply(200, {}))
    rulesets.ensure_rulesets(gh, "o/r")
    assert writes(api) == [(f"PUT {RS}/1", REVIEW)]
    assert "ruleset agt: review: updated\n" in capsys.readouterr().out


def test_other_rulesets_are_left_alone(api, gh):
    theirs = {"id": 9, "name": "release tags", "source_type": "Repository"}
    api.on(LIST, Reply(body=[theirs]))
    api.on(f"POST {RS}", Reply(201, {}), Reply(201, {}))
    rulesets.ensure_rulesets(gh, "o/r")
    assert [route for route, _ in writes(api)] == [f"POST {RS}", f"POST {RS}"]


def test_private_repo_without_pro_is_reported_not_enforced(api, gh, capsys):
    msg = "Upgrade to GitHub Pro or make this repository public to enable this feature."
    api.on(LIST, Reply(403, {"message": msg}))
    rulesets.ensure_rulesets(gh, "o/r")
    assert capsys.readouterr().out == (
        "rulesets: unavailable (a private repo needs GitHub Pro); merges are NOT enforced\n"
    )


def test_other_403s_are_errors(api, gh):
    api.on(LIST, Reply(403, {"message": "Resource not accessible by integration"}))
    with pytest.raises(github.GitHubError, match="403 Resource not accessible"):
        rulesets.ensure_rulesets(gh, "o/r")


def test_check_mode_reports_without_writing(api, gh, capsys):
    drifted = as_github_returns(OWNER, 2) | {"enforcement": "disabled"}
    api.on(LIST, Reply(body=[drifted]))
    api.on(f"GET {RS}/2", Reply(body=drifted))
    assert rulesets.ensure_rulesets(gh, "o/r", apply=False) is False
    assert writes(api) == []
    assert capsys.readouterr().out == (
        "ruleset agt: review: missing\nruleset agt: only the owner merges: differs\n"
    )


def test_check_mode_counts_unavailable_rulesets_as_a_problem(api, gh):
    api.on(LIST, Reply(403, {"message": "Upgrade to GitHub Pro or make this repository public."}))
    assert rulesets.ensure_rulesets(gh, "o/r", apply=False) is False
