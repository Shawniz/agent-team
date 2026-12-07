"""The rulesets agt setup puts on a project's default branch (SPEC 9).

- "agt: review": changes arrive by pull request with one approving review; a push dismisses
  stale approvals; no force-push or deletion. Nobody can bypass it, no App and no admin.
- "agt: only the owner merges": only repo admins (the owner) may update the branch, and only
  by merging a pull request. A separate ruleset because a bypass covers a whole ruleset.

Required status checks join "agt: review" once the shared workflows exist (phase 3).
"""

from __future__ import annotations

from agt import github
from agt.steps import report

ADMIN_ROLE = 5  # GitHub's RepositoryRole id for "admin"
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
                    "require_last_push_approval": False,
                    "required_review_thread_resolution": False,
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


def matches(have: dict, want: dict) -> bool:
    """True if `have` (as GitHub returns it) enforces exactly `want`.

    GitHub adds defaults to rule parameters, so only the parameters we set are compared.
    """
    if any(have.get(k) != want[k] for k in ("target", "enforcement", "conditions")):
        return False
    if have.get("bypass_actors") != want["bypass_actors"]:
        return False
    have_rules = {r["type"]: r.get("parameters", {}) for r in have["rules"]}
    want_rules = {r["type"]: r.get("parameters", {}) for r in want["rules"]}
    if have_rules.keys() != want_rules.keys() or len(have["rules"]) != len(want["rules"]):
        return False
    return all({k: have_rules[t].get(k) for k in p} == p for t, p in want_rules.items())


def ensure_rulesets(gh: github.GitHub, repo: str, *, apply: bool = True) -> bool:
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
    for want in RULESETS:
        rid = ours.get(want["name"])
        if rid is None:
            state = "created"
            if apply:
                gh.post(path, want)
        elif matches(gh.get(f"{path}/{rid}"), want):
            state = "unchanged"
        else:
            state = "updated"
            if apply:
                gh.put(f"{path}/{rid}", want)
        ok &= report(f"ruleset {want['name']}", state, apply)
    return ok
