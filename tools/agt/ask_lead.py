"""ask-lead: post an engineer's comment for the lead, in the form that wakes it.

    agt ask-lead <issue-or-pr> (--body TEXT | --body-file FILE)

`agt watch` wakes the lead only for an engineer-bot comment that starts with **To the lead**
(agt.watch.TO_LEAD). This command adds that marker, so a plan, a question or a disputed
finding always reaches the lead. <issue-or-pr> is a number (in the origin remote's repo) or
owner/name#number. Run it as the engineer: `agt as engineer -- agt ask-lead ...`.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from agt import github, gitutil
from agt.errors import AgtError
from agt.watch import TO_LEAD


def body(text: str) -> str:
    text = text.strip()
    if text.startswith(TO_LEAD):
        text = text[len(TO_LEAD) :].lstrip(":").strip()
    if not text:
        raise AgtError("the message for the lead is empty", code=2)
    return f"{TO_LEAD}\n\n{text}"


def ask(gh: github.GitHub, repo: str, number: int, text: str) -> int:
    posted = gh.post(f"/repos/{repo}/issues/{number}/comments", {"body": body(text)})
    print(f"ASKED: {repo}#{number}: the lead is woken at the next poll")
    print(posted["html_url"])
    return 0


def main(argv: list[str], prog: str = "agt ask-lead") -> int:
    parser = argparse.ArgumentParser(prog=prog, description="post a comment for the lead")
    parser.add_argument("item", help="issue or PR number, or owner/name#number")
    given = parser.add_mutually_exclusive_group(required=True)
    given.add_argument("--body", help="the message")
    given.add_argument("--body-file", type=Path, help="a file holding the message")
    args = parser.parse_args(argv)
    text = args.body if args.body is not None else args.body_file.read_text()
    repo, number = gitutil.issue_ref(args.item, what="item")
    return ask(github.GitHub(github.token()), repo, number, text)
