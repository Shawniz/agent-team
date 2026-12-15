"""escalate: hand a decision to the owner (SPEC 4.3, 5.2).

    agt escalate <issue-or-pr> --decision TEXT --options TEXT --options TEXT ...
                 --recommend TEXT --test {1,2,3,4} [--merge-only]

Posts a structured comment that @mentions the repo owner, adds `needs-owner`, and shows a
banner on this Mac. `agt launch` refuses a `needs-owner` item, so its work waits. With
--merge-only the label is `needs-owner-merge` instead: only the PR's merge waits (`agt handoff`
refuses either label), and updates and reviews go on. --test is the escalation test the
decision meets (team/roles/lead.md).
The comment starts with a hidden marker so the watcher can find it. The owner answers with a
comment on the item, or by removing the label. <issue-or-pr> is a number (in the origin
remote's repo) or owner/name#number. Run it as the lead: `agt as lead -- agt escalate ...`.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable

from agt import github, gitutil, notify
from agt.errors import AgtError

LABEL = "needs-owner"  # work on the item waits: `agt launch` refuses it
MERGE_LABEL = "needs-owner-merge"  # only the merge waits; the work goes on
LABELS = (LABEL, MERGE_LABEL)
MARKER = "<!-- agt:escalation -->"
TESTS = {
    1: "hard to undo",
    2: "costs money",
    3: "changes what others depend on",
    4: "changes a commitment or needs an exception to a safeguard",
}


def comment(
    owner: str,
    decision: str,
    options: list[str],
    recommend: str,
    test: int,
    merge_only: bool = False,
) -> str:
    label, meanwhile = (
        (MERGE_LABEL, "Only the merge waits: work on this goes on meanwhile.")
        if merge_only
        else (LABEL, "The team carries on with other work meanwhile.")
    )
    listed = "\n".join(f"{i}. {opt}" for i, opt in enumerate(options, 1))
    return (
        f"{MARKER}\n"
        f"@{owner} **Needs the owner** (escalation test {test}: {TESTS[test]})\n\n"
        f"**Decision:** {decision}\n\n"
        f"**Options:**\n{listed}\n\n"
        f"**Recommendation:** {recommend}\n\n"
        f"To answer, comment here or remove `{label}`. {meanwhile}"
    )


def _check(decision: str, options: list[str], recommend: str) -> None:
    for flag, text in [("--decision", decision), ("--recommend", recommend)] + [
        ("--options", opt) for opt in options
    ]:
        if not text.strip():
            raise AgtError(f"{flag} is empty", code=2)
    if len(options) < 2:
        raise AgtError("give at least two --options: one option is not a decision", code=2)


def escalate(
    gh: github.GitHub,
    repo: str,
    number: int,
    decision: str,
    options: list[str],
    recommend: str,
    test: int,
    *,
    merge_only: bool = False,
    banner: Callable[[str, str], None] = notify.banner,
) -> int:
    _check(decision, options, recommend)
    owner = repo.split("/")[0]
    posted = gh.post(
        f"/repos/{repo}/issues/{number}/comments",
        {"body": comment(owner, decision, options, recommend, test, merge_only)},
    )
    gh.post(
        f"/repos/{repo}/issues/{number}/labels", {"labels": [MERGE_LABEL if merge_only else LABEL]}
    )
    print(f"ESCALATED: {repo}#{number} needs the owner: {decision}")
    print(posted["html_url"])
    try:
        banner(f"agt: {repo}#{number} needs you", decision)
    except AgtError as e:
        raise AgtError(f"escalation posted on {repo}#{number}, but {e}") from e
    return 0


def main(argv: list[str], prog: str = "agt escalate") -> int:
    parser = argparse.ArgumentParser(prog=prog, description="hand a decision to the owner")
    parser.add_argument("item", help="issue or PR number, or owner/name#number")
    parser.add_argument("--decision", required=True, help="the decision the owner must make")
    parser.add_argument(
        "--options", required=True, action="append", help="one option (repeat for each)"
    )
    parser.add_argument("--recommend", required=True, help="the lead's recommendation and why")
    parser.add_argument(
        "--test", required=True, type=int, choices=sorted(TESTS), help="escalation test met"
    )
    parser.add_argument(
        "--merge-only",
        action="store_true",
        help=f"only the merge waits on the answer: label {MERGE_LABEL}, which launches allow",
    )
    args = parser.parse_args(argv)
    repo, number = gitutil.issue_ref(args.item, what="item")
    return escalate(
        github.GitHub(github.token()),
        repo,
        number,
        args.decision,
        args.options,
        args.recommend,
        args.test,
        merge_only=args.merge_only,
    )
