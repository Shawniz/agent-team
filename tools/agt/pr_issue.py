"""pr-issue: fail unless a pull request links the issue it closes.

    agt pr-issue <pr>            (a number in the origin remote's repo, or owner/name#number)

The PR description must name an issue with a GitHub closing keyword ("Closes #7",
"fixes o/r#7"), and every issue it names that way must exist and be an issue.
"""

from __future__ import annotations

import argparse
import re

from agt import github, gitutil

# GitHub's closing keywords; "Closes: #7" also links.
CLOSING = re.compile(
    r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?):?\s+([\w.-]+/[\w.-]+)?#(\d+)\b", re.I
)


def closing_refs(body: str, repo: str) -> list[tuple[str, int]]:
    """(owner/name, number) for each issue the body closes; a bare #N is in `repo`."""
    return [(r or repo, int(n)) for r, n in CLOSING.findall(body)]


def run(gh: github.GitHub, repo: str, number: int) -> int:
    pr = gh.get(f"/repos/{repo}/pulls/{number}")
    refs = closing_refs(pr["body"] or "", repo)
    if not refs:
        print(f"FAIL: {repo}#{number} links no issue; add 'Closes #<issue>' to its description")
        return 1
    ok = True
    for ref_repo, ref in refs:
        try:
            issue = gh.get(f"/repos/{ref_repo}/issues/{ref}")
        except github.GitHubError as e:
            if e.status != 404:
                raise
            issue = None
        if issue is None:
            print(f"FAIL: {ref_repo}#{ref} not found")
        elif "pull_request" in issue:
            print(f"FAIL: {ref_repo}#{ref} is a pull request, not an issue")
        else:
            print(f"OK: {repo}#{number} closes {ref_repo}#{ref}")
            continue
        ok = False
    return 0 if ok else 1


def main(argv: list[str], prog: str = "agt pr-issue") -> int:
    parser = argparse.ArgumentParser(prog=prog, description=__doc__.splitlines()[0])
    parser.add_argument("pr", help="pull request number, or owner/name#number")
    args = parser.parse_args(argv)
    repo, number = gitutil.issue_ref(args.pr, what="pull request")
    return run(github.GitHub(github.token()), repo, number)
