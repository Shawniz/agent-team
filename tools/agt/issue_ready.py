"""Record an issue-lint result on the issue: the `ready` label and one lint comment.

Pass: add `ready`; an earlier lint comment is rewritten to say the issue now passes.
Fail: remove `ready`; post the failures as a comment, or rewrite the earlier one.
The lint comment is the one starting with MARKER, so an issue has at most one.
`needs-info` is not touched: whether questions block an issue is draft-issue's call.
"""

from __future__ import annotations

from agt import github

READY = "ready"
MARKER = "<!-- agt:issue-lint -->"


def comment_body(fails: list[str]) -> str:
    if not fails:
        return f"{MARKER}\n**issue-lint:** the issue now passes and is labelled `{READY}`."
    lines = [
        MARKER,
        f"**issue-lint:** not `{READY}`. Edit the issue to fix these; it is checked again on save.",
        "",
        *(f"- {fail}" for fail in fails),
    ]
    return "\n".join(lines)


def apply(gh: github.GitHub, repo: str, number: int, labels: list[str], fails: list[str]) -> None:
    """Make the issue's `ready` label and lint comment match `fails`. `labels` are lowercase."""
    issue = f"/repos/{repo}/issues/{number}"
    if not fails and READY not in labels:
        gh.post(f"{issue}/labels", {"labels": [READY]})
        print(f"label {READY}: added")
    elif fails and READY in labels:
        gh.delete(f"{issue}/labels/{READY}")
        print(f"label {READY}: removed")

    body = comment_body(fails)
    comments = gh.paginate(f"{issue}/comments")
    earlier = next((c for c in comments if c["body"].startswith(MARKER)), None)
    if earlier is None:
        if fails:
            gh.post(f"{issue}/comments", {"body": body})
            print("lint comment: posted")
    elif earlier["body"] != body:
        gh.patch(f"/repos/{repo}/issues/comments/{earlier['id']}", {"body": body})
        print("lint comment: updated")
