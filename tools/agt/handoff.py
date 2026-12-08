"""handoff: the merge-ready summary of a pull request (SPEC 8).

`gather` reads what the owner needs for a merge decision: the PR and the issues it closes,
the reviewer's verdict on the head SHA and the rounds taken, each required check on that
SHA, and the acceptance criteria ticked in the PR body. `Summary.problems` lists every
reason the PR isn't merge-ready; a handoff is only posted when there are none.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from agt import github
from agt.pr_issue import closing_refs

VERDICT = "Review of "
PASSING = {"success", "neutral", "skipped"}  # conclusions GitHub counts as passing
SECTION = re.compile(r"^\s*(?:#{1,6}\s+(.+?)|\*\*([^*]+?)\*\*.*?)\s*$")  # heading or **Label:**
CRITERION = re.compile(r"^\s*[-*]\s+\[([ xX])\]\s+(.+?)\s*$")


@dataclass(frozen=True)
class Check:
    name: str
    state: str  # success, failure (or another conclusion), pending, missing


@dataclass
class Summary:
    repo: str
    number: int
    title: str
    url: str
    sha: str
    state: str
    draft: bool
    base: str
    issues: list[str]
    approved: bool
    verdict: str | None  # the reviewer's verdict line on `sha`, after "Review of <sha>: "
    rounds: int
    checks: list[Check]
    criteria: list[tuple[bool, str]] = field(default_factory=list)

    def problems(self) -> list[str]:
        found = []
        if self.state != "open":
            found.append(f"the PR is {self.state}")
        if self.draft:
            found.append("the PR is a draft")
        if not self.issues:
            found.append("the PR links no issue it closes")
        if not self.approved:
            found.append(f"no approving review on the head SHA {self.sha}")
        if self.verdict is None:
            found.append(f"no reviewer verdict on the head SHA {self.sha}")
        elif not self.verdict.startswith("approve,") or "not eligible" in self.verdict:
            found.append(f"the verdict on {self.sha} is not an approve: {self.verdict}")
        if not self.checks:
            found.append(f"no required checks on {self.base}")
        found += [
            f"required check {c.name}: {c.state}" for c in self.checks if c.state != "success"
        ]
        if not self.criteria:
            found.append("no acceptance criteria in the PR body")
        found += [
            f"acceptance criterion not ticked: {text}" for done, text in self.criteria if not done
        ]
        return found


def criteria(body: str) -> list[tuple[bool, str]]:
    """The checklist under the body's "Acceptance criteria" heading or bold label."""
    found: list[tuple[bool, str]] = []
    inside = False
    for line in body.splitlines():
        if section := SECTION.match(line):
            label = (section.group(1) or section.group(2)).strip().rstrip(":").strip()
            inside = label.lower() == "acceptance criteria"
        elif inside and (item := CRITERION.match(line)):
            found.append((item.group(1) != " ", item.group(2)))
    return found


def _approved(reviews: list[dict], sha: str) -> bool:
    """Whether the last approving or blocking review on `sha` approves it."""
    decisive = [
        r
        for r in reviews
        if r["commit_id"] == sha and r["state"] in ("APPROVED", "CHANGES_REQUESTED")
    ]
    return bool(decisive) and max(decisive, key=lambda r: r["id"])["state"] == "APPROVED"


def _checks(gh: github.GitHub, repo: str, base: str, sha: str) -> list[Check]:
    rules = gh.paginate(f"/repos/{repo}/rules/branches/{base}")
    names = [
        c["context"]
        for rule in rules
        if rule["type"] == "required_status_checks"
        for c in rule["parameters"]["required_status_checks"]
    ]
    latest: dict[str, dict] = {}
    for r in gh.get(f"/repos/{repo}/commits/{sha}/check-runs?per_page=100")["check_runs"]:
        if r["name"] not in latest or r["id"] > latest[r["name"]]["id"]:
            latest[r["name"]] = r
    statuses = {
        s["context"]: s["state"] for s in gh.get(f"/repos/{repo}/commits/{sha}/status")["statuses"]
    }
    checks = []
    for name in dict.fromkeys(names):
        if run := latest.get(name):
            if run["status"] != "completed":
                state = "pending"
            else:
                state = "success" if run["conclusion"] in PASSING else run["conclusion"]
        else:
            state = statuses.get(name, "missing")
        checks.append(Check(name, state))
    return checks


def gather(gh: github.GitHub, repo: str, number: int) -> Summary:
    pr = gh.get(f"/repos/{repo}/pulls/{number}")
    sha, base, body = pr["head"]["sha"], pr["base"]["ref"], pr["body"] or ""
    verdicts = [
        c["body"].strip()
        for c in gh.paginate(f"/repos/{repo}/issues/{number}/comments")
        if c["body"].startswith(VERDICT)
    ]
    on_head = [v[len(f"{VERDICT}{sha}: ") :] for v in verdicts if v.startswith(f"{VERDICT}{sha}: ")]
    return Summary(
        repo=repo,
        number=number,
        title=pr["title"],
        url=pr["html_url"],
        sha=sha,
        state=pr["state"],
        draft=pr["draft"],
        base=base,
        issues=[f"{r}#{n}" for r, n in closing_refs(body, repo)],
        approved=_approved(gh.paginate(f"/repos/{repo}/pulls/{number}/reviews"), sha),
        verdict=on_head[-1] if on_head else None,
        rounds=len(verdicts),
        checks=_checks(gh, repo, base, sha),
        criteria=criteria(body),
    )
