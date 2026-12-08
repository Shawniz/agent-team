"""claim / release: the claim lock on an issue (SPEC 7.2).

    agt claim <issue> <engineer>     add in-progress:<engineer>; refuse if another claim exists
    agt release <issue>              remove the issue's in-progress:* claim

A claim is the label `in-progress:<engineer>`. Claiming an issue this engineer already holds
succeeds without change. GitHub can't add a label only if another is absent, and the reply to
an add doesn't show a label added at the same moment (seen on the sandbox), so after adding,
claim waits SETTLE seconds and reads the labels again. If another claim is there too, the
claim labelled first wins (the issue's label events are numbered in order) and every other
claimant removes its own label and refuses. <issue> is a number (in the origin remote's repo)
or owner/name#number. Exit 0 claimed or released, 1 refused.
"""

from __future__ import annotations

import argparse
import re
import time
from collections.abc import Callable
from urllib.parse import quote

from agt import github, gitutil
from agt.errors import AgtError
from agt.setup import label_path

PREFIX = "in-progress:"
COLOR = "5319e7"
ENGINEER = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
SETTLE = 3.0  # seconds for a concurrent add to show up in reads


def check_engineer(name: str) -> str:
    if not ENGINEER.fullmatch(name):
        raise AgtError(
            f"engineer name must be lowercase letters, digits and '-' (at most 40), not {name!r}",
            code=2,
        )
    return name


def holders(label_list: list[dict]) -> list[str]:
    """The engineers named by in-progress:* labels, in the order given."""
    return [
        lab["name"][len(PREFIX) :] for lab in label_list if lab["name"].lower().startswith(PREFIX)
    ]


def _issue(gh: github.GitHub, repo: str, number: int) -> dict:
    issue = gh.get(f"/repos/{repo}/issues/{number}")
    if "pull_request" in issue:
        raise AgtError(f"{repo}#{number} is a pull request, not an issue")
    return issue


def _ensure_label(gh: github.GitHub, repo: str, name: str) -> None:
    try:
        gh.get(label_path(repo, name))
        return
    except github.GitHubError as e:
        if e.status != 404:
            raise
    body = {"name": name, "color": COLOR, "description": "Claimed by an engineer (agt claim)"}
    try:
        gh.post(f"/repos/{repo}/labels", body)
    except github.GitHubError as e:
        if e.status != 422:  # 422: created by a concurrent claim
            raise


def _remove(gh: github.GitHub, repo: str, number: int, name: str) -> None:
    try:
        gh.delete(f"/repos/{repo}/issues/{number}/labels/{quote(name, safe='')}")
    except github.GitHubError as e:
        if e.status != 404:  # 404: already gone
            raise


def first_labelled(events: list[dict], names: list[str]) -> str:
    """Of `names`, the label whose most recent `labeled` event came first."""
    last: dict[str, int] = {}
    for event in events:
        if event.get("event") == "labeled" and (name := event["label"]["name"]) in names:
            last[name] = max(last.get(name, 0), event["id"])
    missing = [n for n in names if n not in last]
    if missing:
        raise AgtError(f"no labeled event for {', '.join(missing)} yet; run claim again")
    return min(names, key=lambda n: last[n])


def claim(
    gh: github.GitHub,
    repo: str,
    number: int,
    engineer: str,
    *,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    check_engineer(engineer)
    issue = _issue(gh, repo, number)
    if issue.get("state") == "closed":
        raise AgtError(f"{repo}#{number} is closed")
    current = holders(issue["labels"])
    others = [h for h in current if h != engineer]
    if others:
        print(f"REFUSED: {repo}#{number} is already claimed by {', '.join(others)}")
        return 1
    if current:
        print(f"CLAIMED: {repo}#{number} by {engineer} (already)")
        return 0
    label = PREFIX + engineer
    _ensure_label(gh, repo, label)
    gh.post(f"/repos/{repo}/issues/{number}/labels", {"labels": [label]})
    sleep(SETTLE)
    claims = [lab["name"] for lab in _issue(gh, repo, number)["labels"]]
    claims = [n for n in claims if n.lower().startswith(PREFIX)]
    if label not in claims:
        raise AgtError(f"{label} is not on {repo}#{number} after adding it; run claim again")
    if len(claims) > 1:
        events = gh.paginate(f"/repos/{repo}/issues/{number}/events")
        if first_labelled(events, claims) != label:
            _remove(gh, repo, number, label)
            others = [n[len(PREFIX) :] for n in claims if n != label]
            print(f"REFUSED: {repo}#{number} is already claimed by {', '.join(others)}")
            return 1
    print(f"CLAIMED: {repo}#{number} by {engineer}")
    return 0


def release(gh: github.GitHub, repo: str, number: int) -> int:
    issue = _issue(gh, repo, number)
    current = [lab["name"] for lab in issue["labels"] if lab["name"].lower().startswith(PREFIX)]
    if not current:
        print(f"RELEASED: {repo}#{number} was not claimed")
        return 0
    for name in current:
        _remove(gh, repo, number, name)
    print(f"RELEASED: {repo}#{number} (was {', '.join(holders(issue['labels']))})")
    return 0


def main(argv: list[str], prog: str = "agt claim") -> int:
    parser = argparse.ArgumentParser(prog=prog, description="claim an issue for an engineer")
    parser.add_argument("issue", help="issue number, or owner/name#number")
    parser.add_argument("engineer", help="the engineer's name, as in in-progress:<engineer>")
    args = parser.parse_args(argv)
    repo, number = gitutil.issue_ref(args.issue)
    return claim(github.GitHub(github.token()), repo, number, args.engineer)


def release_main(argv: list[str], prog: str = "agt release") -> int:
    parser = argparse.ArgumentParser(prog=prog, description="remove an issue's claim")
    parser.add_argument("issue", help="issue number, or owner/name#number")
    args = parser.parse_args(argv)
    repo, number = gitutil.issue_ref(args.issue)
    return release(github.GitHub(github.token()), repo, number)
