"""pr-update: is a PR's head only its base merged in, since the reviewer approved?

    agt pr-update <pr>       (a number in the origin remote's repo, or owner/name#number)

Run in a checkout of the project (the reviewer's worktree). Reads the reviewer's verdict
lines (`Review of <sha>: ...`) and takes the last one on an earlier SHA. The head is an
UPDATE when that verdict approved and every commit from it to the head (first parents) is
a merge whose other parents are already in the base branch: the engineer brought the base
in (`work-issue` update mode) and changed nothing else. It prints the merges, to review
with `git show --remerge-diff`, and the approved review's round, which an update keeps;
exit 0. Anything else needs a FULL REVIEW (exit 1), with the reason.

It doesn't fetch: it takes `origin/<base>` as it is. `agt launch reviewer` fetched the base
before the session started (the reviewer's sandbox can't write the worktree's git data, so a
fetch there fails). Run by hand outside a review session, `git fetch` first.
"""

from __future__ import annotations

import argparse
import re

from agt import github, gitutil
from agt.handoff import VERDICT

LINE = re.compile(
    rf"{VERDICT}([0-9a-f]{{40}}): (?:update of [0-9a-f]+, )?(approve|changes-requested)\b"
)
ROUND = re.compile(r"\(round (\d+) of \d+\)")


def merges_only(approved: str, head: str, base: str) -> list[str] | None:
    """The merges (newest first) that take `approved` to `head`, each bringing in only
    commits already in `base`; None if `head` has anything else since `approved`."""
    if (
        head == approved
        or gitutil.run_git("merge-base", "--is-ancestor", approved, head).returncode
    ):
        return None
    walk = gitutil.git("rev-list", "--first-parent", "--parents", f"{approved}..{head}")
    merges = []
    for line in walk.splitlines():
        commit, first, *others = line.split()
        if not others:
            return None  # a commit of its own
        for other in others:
            if gitutil.run_git("merge-base", "--is-ancestor", other, base).returncode:
                return None  # brings in something that isn't the base
        merges.append(commit)
    # the first-parent walk must end on the approved commit, not pass beside it
    if first != approved:
        return None
    return merges


def run(gh: github.GitHub, repo: str, number: int) -> int:
    pr = gh.get(f"/repos/{repo}/pulls/{number}")
    head, base = pr["head"]["sha"], pr["base"]["ref"]
    earlier = [
        m
        for c in gh.paginate(f"/repos/{repo}/issues/{number}/comments")
        if (m := LINE.match(c["body"].strip())) and m.group(1) != head
    ]
    if not earlier:
        print(f"FULL REVIEW: #{number} has no earlier review")
        return 1
    approved, verdict = earlier[-1].groups()
    round_ = ROUND.search(earlier[-1].string)
    if verdict != "approve":
        print(f"FULL REVIEW: the last review of #{number} requested changes ({approved[:7]})")
        return 1
    merges = merges_only(approved, head, f"origin/{base}")
    if merges is None:
        besides = f"besides merging origin/{base}"
        print(f"FULL REVIEW: #{number} at {head[:7]} has changes since {approved[:7]} {besides}")
        return 1
    print(
        f"UPDATE: #{number} at {head[:7]} merges origin/{base} into {approved[:7]}, "
        f"approved in round {round_.group(1) if round_ else '?'}. Review each merge's resolution:"
    )
    for m in merges:
        print(f"  git show --remerge-diff {m}")
    return 0


def main(argv: list[str], prog: str = "agt pr-update") -> int:
    parser = argparse.ArgumentParser(prog=prog, description=__doc__.splitlines()[0])
    parser.add_argument("pr", help="pull request number, or owner/name#number")
    args = parser.parse_args(argv)
    repo, number = gitutil.issue_ref(args.pr, what="pull request")
    return run(github.GitHub(github.token()), repo, number)
