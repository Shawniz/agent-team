"""The rulesets agt setup puts on a project's default branch (SPEC 9).

- "agt: review": changes arrive by pull request with one approving review; a push dismisses
  stale approvals; no force-push or deletion. Nobody can bypass it, no App and no admin.
- "agt: only the owner merges": only repo admins (the owner) may update the branch, and only
  by merging a pull request. A separate ruleset because a bypass covers a whole ruleset.

"agt: review" also requires agt's pr-checks (reported by GitHub Actions) and the project's
own CI checks named by review.requiredCheck in .agentconfig. protected-paths is not required:
it flags work the lead must approve, which may then be merged.
"""

from __future__ import annotations

import copy
from collections.abc import Sequence

from agt import github
from agt.steps import report

ADMIN_ROLE = 5  # GitHub's RepositoryRole id for "admin"
GITHUB_ACTIONS = 15368  # the GitHub Actions App: only it may report agt's checks
AGT_CHECKS = ["pr-checks / pr-size", "pr-checks / pr-issue"]  # <stub job> / <called job>
DEFAULT_BRANCH = {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}}
RULESETS = [
    {
        "name": "agt: review",
        "target": "branch",
        "enforcement": "active",
        "bypass_actors": [],
        "conditions": DEFAULT_BRANCH,
        "rules": [
            {"type": "deletion"},
            {"type": "non_fast_forward"},
            {
                "type": "pull_request",
                "parameters": {
                    "required_approving_review_count": 1,
                    "dismiss_stale_reviews_on_push": True,
                    "require_code_owner_review": False,
                    "require_last_push_approval": True,  # the reviewer can push (SPEC 10)
                    "required_review_thread_resolution": False,
                },
            },
            {
                "type": "required_status_checks",
                "parameters": {
                    "strict_required_status_checks_policy": False,
                    "required_status_checks": [
                        {"context": c, "integration_id": GITHUB_ACTIONS} for c in AGT_CHECKS
                    ],
                },
            },
        ],
    },
    {
        "name": "agt: only the owner merges",
        "target": "branch",
        "enforcement": "active",
        "bypass_actors": [
            {"actor_id": ADMIN_ROLE, "actor_type": "RepositoryRole", "bypass_mode": "pull_request"}
        ],
        "conditions": DEFAULT_BRANCH,
        "rules": [{"type": "update"}],
    },
]
# GitHub's 403 message when a private repo's plan has no rulesets.
NEEDS_PRO = "Upgrade to GitHub Pro"


def wanted(project_checks: Sequence[str]) -> list[dict]:
    """RULESETS with the project's own required checks added to "agt: review"."""
    rulesets = copy.deepcopy(RULESETS)
    for rule in rulesets[0]["rules"]:
        if rule["type"] == "required_status_checks":
            rule["parameters"]["required_status_checks"] += [{"context": c} for c in project_checks]
    return rulesets


def matches(have: dict, want: dict) -> bool:
    """True if `have` (as GitHub returns it) enforces exactly `want`.

    GitHub adds defaults to rule parameters, so only the parameters we set are compared.
    GitHub leaves out bypass_actors for a token without repo admin (the bots); they are
    compared only when present, and the caller reports that they weren't seen.
    """
    if any(have.get(k) != want[k] for k in ("target", "enforcement", "conditions")):
        return False
    if "bypass_actors" in have and have["bypass_actors"] != want["bypass_actors"]:
        return False
    have_rules = {r["type"]: r.get("parameters", {}) for r in have["rules"]}
    want_rules = {r["type"]: r.get("parameters", {}) for r in want["rules"]}
    if have_rules.keys() != want_rules.keys() or len(have["rules"]) != len(want["rules"]):
        return False
    return all({k: have_rules[t].get(k) for k in p} == p for t, p in want_rules.items())


def ensure_rulesets(
    gh: github.GitHub, repo: str, *, project_checks: Sequence[str] = (), apply: bool = True
) -> bool:
    path = f"/repos/{repo}/rulesets"
    try:
        listed = gh.paginate(path)
    except github.GitHubError as e:
        if e.status == 403 and NEEDS_PRO in str(e):
            print(
                "rulesets: unavailable (a private repo needs GitHub Pro); merges are NOT enforced"
            )
            return False
        raise
    ours = {r["name"]: r["id"] for r in listed if r.get("source_type") == "Repository"}
    ok = True
    for want in wanted(project_checks):
        rid = ours.get(want["name"])
        if rid is None:
            state = "created"
            if apply:
                gh.post(path, want)
        elif matches(have := gh.get(f"{path}/{rid}"), want):
            state = "unchanged" if "bypass_actors" in have else "unseen"
        else:
            state = "updated"
            if apply:
                gh.put(f"{path}/{rid}", want)
        ok &= report(f"ruleset {want['name']}", state, apply)
    return ok
