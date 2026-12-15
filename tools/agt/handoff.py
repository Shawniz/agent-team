"""handoff: hand a merge-ready pull request to the owner (SPEC 8).

    agt handoff <pr> [--owner-decision TEXT]


`gather` reads what the owner needs for a merge decision: the PR and the issues it closes,
the reviewer's verdict on the head SHA and the rounds taken, each required check on that
SHA, the acceptance criteria ticked in the PR body, and the reviewer's suggestions on that
SHA (nobody acts on them after an approval, so the owner sees them before merging).
`Summary.problems` lists every reason the PR isn't merge-ready; a handoff is only posted
when there are none. Otherwise it prints NOT READY and each problem, and exits 1.

The handoff is a PR comment that @mentions the repo owner, plus a banner on this Mac. It is
posted once per head SHA: its first line is a hidden marker naming the SHA, its text names
the head too, and a re-run on the same SHA posts nothing. A handoff for an older head is
hidden as outdated (`hide`): collapsed through GraphQL's minimizeComment (OUTDATED), and its
text starts with **Outdated:** under a renamed marker, so it is no longer a handoff. Each
handoff run hides the lead's handoffs for other SHAs; `agt watch` does when a head moves.
--owner-decision restates escalations the owner already answered, with links (default:
none); an unanswered one is escalated, not handed off. <pr> is a number (in the origin
remote's repo) or owner/name#number.
Run it as the lead: `agt as lead -- agt handoff <pr>`.
"""

from __future__ import annotations

import argparse
import re
from collections.abc import Callable
from dataclasses import dataclass, field

from agt import apps, escalate, github, gitutil, notify
from agt.errors import AgtError
from agt.pr_issue import closing_refs

VERDICT = "Review of "
UPDATE = re.compile(r"^update of [0-9a-f]+, ")  # an update review's verdict starts so
MARKER = "<!-- agt:handoff {sha} -->"
HANDOFF = re.compile(r"<!-- agt:handoff ([0-9a-f]+) -->\n")  # a handoff's first line
OUTDATED = "<!-- agt:handoff-outdated {sha} -->"
MINIMIZE = (
    "mutation($id: ID!) { minimizeComment(input: {subjectId: $id, classifier: OUTDATED})"
    " { minimizedComment { isMinimized } } }"
)
PASSING = {"success", "neutral", "skipped"}  # conclusions GitHub counts as passing
SECTION = re.compile(r"^\s*(?:#{1,6}\s+(.+?)|\*\*([^*]+?)\*\*.*?)\s*$")  # heading or **Label:**
CRITERION = re.compile(r"^\s*[-*]\s+\[([ xX])\]\s+(.+?)\s*$")
SUGGESTION = "**suggestion:**"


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
    suggestions: list[tuple[str, str, str]] = field(default_factory=list)  # path, link, text
    handed_off: str | None = None  # link to an earlier handoff of this SHA
    outdated: list[dict] = field(default_factory=list)  # unhidden handoffs of other SHAs
    base_failed: dict[str, str] = field(default_factory=dict)  # failed checks on the base
    escalated: list[str] = field(default_factory=list)  # needs-owner labels on the PR

    def problems(self) -> list[str]:
        found = []
        if self.state != "open":
            found.append(f"the PR is {self.state}")
        if self.draft:
            found.append("the PR is a draft")
        if self.base_failed:
            failed = ", ".join(f"{n}: {c}" for n, c in self.base_failed.items())
            found.append(f"{self.base} is red ({failed}): fix it before handing off")
        found += [
            f"waiting on the owner ({label}): answer it before handing off"
            for label in self.escalated
        ]
        if not self.issues:
            found.append("the PR links no issue it closes")
        if not self.approved:
            found.append(f"no approving review on the head SHA {self.sha}")
        if self.verdict is None:
            found.append(f"no reviewer verdict on the head SHA {self.sha}")
        elif (
            not UPDATE.sub("", self.verdict, count=1).startswith("approve,")
            or "not eligible" in self.verdict
        ):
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


def suggestions(findings: list[dict], sha: str) -> list[tuple[str, str, str]]:
    """The reviewer's suggestions made on `sha` (path, link, first line), not replies."""
    return [
        (f["path"], f["html_url"], f["body"].strip()[len(SUGGESTION) :].strip().splitlines()[0])
        for f in findings
        if f["original_commit_id"] == sha
        and not f.get("in_reply_to_id")
        and f["body"].strip().startswith(SUGGESTION)
    ]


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


def failed(runs: list[dict]) -> dict[str, str]:
    """The checks that finished failing (latest run per name); unfinished ones don't count."""
    latest: dict[str, dict] = {}
    for r in runs:
        if r["name"] not in latest or r["id"] > latest[r["name"]]["id"]:
            latest[r["name"]] = r
    return {
        name: r["conclusion"]
        for name, r in latest.items()
        if r["status"] == "completed" and r["conclusion"] not in PASSING
    }


def gather(gh: github.GitHub, repo: str, number: int) -> Summary:
    pr = gh.get(f"/repos/{repo}/pulls/{number}")
    sha, base, body = pr["head"]["sha"], pr["base"]["ref"], pr["body"] or ""
    comments = gh.paginate(f"/repos/{repo}/issues/{number}/comments")
    verdicts = [c["body"].strip() for c in comments if c["body"].startswith(VERDICT)]
    marker = MARKER.format(sha=sha)
    earlier = [c["html_url"] for c in comments if c["body"].startswith(marker)]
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
        rounds=sum(1 for v in verdicts if ": update of " not in v),  # an update is no round
        checks=_checks(gh, repo, base, sha),
        criteria=criteria(body),
        suggestions=suggestions(gh.paginate(f"/repos/{repo}/pulls/{number}/comments"), sha),
        handed_off=earlier[0] if earlier else None,
        outdated=outdated(comments, sha),
        base_failed=failed(
            gh.get(f"/repos/{repo}/commits/{base}/check-runs?per_page=100")["check_runs"]
        ),
        escalated=[x["name"] for x in pr.get("labels", []) if x["name"] in escalate.LABELS],
    )


def comment(s: Summary, owner_decision: str) -> str:
    checks = "\n".join(f"  - {c.name}: {c.state}" for c in s.checks)
    ticked = "\n".join(f"  - [x] {text}" for _, text in s.criteria)
    if s.suggestions:
        listed = "\n".join(f"  - [{path}]({url}): {text}" for path, url, text in s.suggestions)
        open_ = (
            f"- **Open suggestions** (reply on one to have it done; merging leaves it):\n{listed}"
        )
    else:
        open_ = "- **Open suggestions:** none"
    return (
        f"{MARKER.format(sha=s.sha)}\n"
        f"@{s.repo.split('/')[0]} **Ready for your merge decision:** [{s.title}]({s.url})"
        f" at head `{s.sha}`\n\n"
        f"- **Closes:** {', '.join(s.issues)}\n"
        f"- **Review:** {s.verdict} SHA reviewed: `{s.sha}`. Rounds taken: {s.rounds}.\n"
        f"- **Required checks:**\n{checks}\n"
        f"- **Acceptance criteria** (covering tests in each line):\n{ticked}\n"
        f"{open_}\n"
        f"- **Owner decisions (answered):** {owner_decision}"
    )


def outdated(comments: list[dict], sha: str) -> list[dict]:
    """The handoffs of a SHA other than `sha` that aren't hidden yet."""
    return [c for c in comments if (m := HANDOFF.match(c["body"])) and m.group(1) != sha]


def hide(gh: github.GitHub, repo: str, c: dict, sha: str) -> None:
    """Collapse handoff `c` as outdated (GitHub shows it so), then say so at its top. Its
    marker is renamed, so it no longer counts as a handoff and is not hidden again."""
    old = HANDOFF.match(c["body"]).group(1)
    gh.graphql(MINIMIZE, {"id": c["node_id"]})
    note = (
        f"{OUTDATED.format(sha=old)}\n**Outdated:** this handoff was for `{old}`; the head is"
        f" now `{sha}`. Don't merge on it: wait for a handoff of the new head.\n\n"
    )
    body = note + c["body"].split("\n", 1)[1]
    gh.patch(f"/repos/{repo}/issues/comments/{c['id']}", {"body": body})


def hide_outdated(gh: github.GitHub, repo: str, number: int, sha: str, lead: str) -> None:
    """Hide the lead's handoffs on PR `number` for heads other than `sha`."""
    comments = gh.paginate(f"/repos/{repo}/issues/{number}/comments")
    _hide(gh, repo, outdated(comments, sha), sha, lead)


def _hide(gh: github.GitHub, repo: str, handoffs: list[dict], sha: str, lead: str) -> None:
    for c in handoffs:
        if c["user"]["login"] == lead:  # only the lead's are handoffs (and its to edit)
            hide(gh, repo, c, sha)


def handoff(
    gh: github.GitHub,
    repo: str,
    number: int,
    owner_decision: str = "none",
    *,
    lead: str,
    banner: Callable[[str, str], None] = notify.banner,
) -> int:
    if not owner_decision.strip():
        raise AgtError("--owner-decision is empty", code=2)
    s = gather(gh, repo, number)
    if problems := s.problems():
        print(f"NOT READY: {repo}#{number}")
        for problem in problems:
            print(f"- {problem}")
        return 1
    _hide(gh, repo, s.outdated, s.sha, lead)
    if s.handed_off:
        print(f"HANDED OFF: {repo}#{number} at {s.sha} (already)")
        print(s.handed_off)
        return 0
    posted = gh.post(
        f"/repos/{repo}/issues/{number}/comments", {"body": comment(s, owner_decision)}
    )
    print(f"HANDED OFF: {repo}#{number} at {s.sha}")
    print(posted["html_url"])
    try:
        banner(f"agt: {repo}#{number} ready to merge", s.title)
    except AgtError as e:
        raise AgtError(f"handoff posted on {repo}#{number}, but {e}") from e
    return 0


def main(argv: list[str], prog: str = "agt handoff") -> int:
    parser = argparse.ArgumentParser(prog=prog, description="hand a merge-ready PR to the owner")
    parser.add_argument("pr", help="PR number, or owner/name#number")
    parser.add_argument(
        "--owner-decision", default="none", help="escalations the owner answered, with links"
    )
    args = parser.parse_args(argv)
    repo, number = gitutil.issue_ref(args.pr, what="pr")
    gh = github.GitHub(github.token())
    return handoff(gh, repo, number, args.owner_decision, lead=apps.bot_login("lead"))
