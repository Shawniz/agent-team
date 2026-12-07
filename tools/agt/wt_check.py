"""wt-check: confirm this session is in its own clean issue worktree.

    wt-check            full start-of-session check (also requires a clean tree)
    wt-check --commit   branch guard only (used by the pre-commit hook)

Exits 0 and prints MY_BRANCH=<branch> when everything is fine. Port of legacy bin/wt-check.
"""

from __future__ import annotations

import os

from agt import gitutil

PROTECTED_BRANCHES = ("main", "master", "develop", "trunk")
HINT = "Start a fresh session from the main checkout with:  wt issue-<N>-<short-slug>"


def shell_pwd() -> str:
    """The directory as the calling shell names it ($PWD), like bash's own $PWD."""
    cwd = os.getcwd()
    pwd = os.environ.get("PWD", "")
    if os.path.isabs(pwd) and os.path.isdir(pwd) and os.path.samefile(pwd, cwd):
        return pwd
    return cwd


def indented(text: str) -> str:
    return "".join(f"  {line}\n" for line in text.splitlines())


def main(argv: list[str], prog: str = "wt-check") -> int:
    # Like legacy, any first argument other than --commit gives a check without the header.
    mode = argv[0] if argv else "start"
    gitutil.require_git_repo()

    top = gitutil.toplevel()
    branch = gitutil.current_branch()
    problems: list[str] = []

    if mode == "start":
        print(f"pwd:      {shell_pwd()}")
        print(f"toplevel: {top}")
        print(f"branch:   {branch or '<detached>'}")
        print("worktrees:")
        print(indented(gitutil.git("worktree", "list")), end="")
        print()

    if not gitutil.in_linked_worktree():
        # The main checkout is for humans. The hook lets their commits through.
        if mode == "--commit":
            return 0
        problems.append("this is the main checkout, not a linked worktree")

    if not branch:
        problems.append("HEAD is detached")
    else:
        if branch in PROTECTED_BRANCHES:
            problems.append(f"on protected branch '{branch}'")
        want = gitutil.expected_wt_name(branch)
        if top.name != want:
            problems.append(
                f"worktree folder '{top.name}' does not match branch '{branch}' (expected "
                f"'{want}'); another session's branch may be checked out here"
            )

    if mode == "start" and (status := gitutil.git("status", "--short")):
        problems.append("uncommitted changes present at session start:\n" + indented(status))

    if problems:
        for p in problems:
            print(f"FAIL: {p}", end="" if p.endswith("\n") else "\n")
        print()
        print(HINT)
        return 1

    print("OK")
    print(f"MY_BRANCH={branch}")
    return 0
