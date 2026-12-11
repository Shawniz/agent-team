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


# ----------------------------------------------------------- required checks


def required(ruleset: dict) -> list[dict]:
    rule = next(r for r in ruleset["rules"] if r["type"] == "required_status_checks")
    return rule["parameters"]["required_status_checks"]


def test_review_requires_agts_pr_checks_from_github_actions():
    assert required(REVIEW) == [
        {"context": "pr-checks / pr-size", "integration_id": rulesets.GITHUB_ACTIONS},
        {"context": "pr-checks / pr-issue", "integration_id": rulesets.GITHUB_ACTIONS},
    ]
    assert "protected-paths" not in str(REVIEW)  # a flag for the lead, not a gate


def test_project_checks_are_required_too_from_any_source():
    review, owner = rulesets.wanted(["ci / test", "lint"])
    assert required(review)[2:] == [{"context": "ci / test"}, {"context": "lint"}]
    assert owner == OWNER
    assert len(required(REVIEW)) == 2  # the constant is not changed


def test_newly_configured_project_check_updates_the_ruleset(api, gh, capsys):
    api.on(LIST, Reply(body=[as_github_returns(REVIEW, 1), as_github_returns(OWNER, 2)]))
    api.on(f"GET {RS}/1", Reply(body=as_github_returns(REVIEW, 1)))
    api.on(f"GET {RS}/2", Reply(body=as_github_returns(OWNER, 2)))
    api.on(f"PUT {RS}/1", Reply(200, {}))
    rulesets.ensure_rulesets(gh, "o/r", project_checks=["test"])
    assert writes(api) == [(f"PUT {RS}/1", rulesets.wanted(["test"])[0])]
    assert "ruleset agt: review: updated\n" in capsys.readouterr().out


def test_review_needs_an_approval_of_the_last_push_by_someone_else():
    """The reviewer App can push (SPEC 10), so it must not approve its own push."""
    rule = next(r for r in REVIEW["rules"] if r["type"] == "pull_request")
    assert rule["parameters"]["require_last_push_approval"] is True
    assert rule["parameters"]["dismiss_stale_reviews_on_push"] is True


def without_bypass(ruleset: dict) -> dict:
    """What GitHub sends a token without repo admin (the bots): no bypass_actors."""
    return {k: v for k, v in ruleset.items() if k != "bypass_actors"}


def test_check_mode_says_bypass_actors_were_not_visible(api, gh, capsys):
    listed = [without_bypass(as_github_returns(r, i)) for i, r in ((1, REVIEW), (2, OWNER))]
    api.on(LIST, Reply(body=listed))
    api.on(f"GET {RS}/1", Reply(body=listed[0]))
    api.on(f"GET {RS}/2", Reply(body=listed[1]))
    assert rulesets.ensure_rulesets(gh, "o/r", apply=False) is True
    assert writes(api) == []
    unseen = "ok, except bypass actors (only an admin can see them)"
    assert capsys.readouterr().out == (
        f"ruleset agt: review: {unseen}\nruleset agt: only the owner merges: {unseen}\n"
    )


def test_drift_is_still_reported_when_bypass_actors_are_not_visible(api, gh, capsys):
    drifted = without_bypass(as_github_returns(OWNER, 2)) | {"enforcement": "disabled"}
    api.on(LIST, Reply(body=[drifted]))
    api.on(f"GET {RS}/2", Reply(body=drifted))
    assert rulesets.ensure_rulesets(gh, "o/r", apply=False) is False
    assert "ruleset agt: only the owner merges: differs\n" in capsys.readouterr().out
