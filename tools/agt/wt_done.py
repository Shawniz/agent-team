"""wt-done: safely remove this session's worktree once its PR is open.

    wt-done            check, then remove
    wt-done --check    check only, change nothing

Refuses (exit 1) if anything would be lost. Never forces. Keeps the branch.
Port of legacy bin/wt-done.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from agt import config, gitutil
from agt.errors import AgtError

DEFAULT_ALLOWED_IGNORED = [
    ".venv/",
    "__pycache__/",
    ".pytest_cache/",
    ".ruff_cache/",
    ".mypy_cache/",
    "node_modules/",
    ".DS_Store",
    ".tox/",
    "target/",
    ".next/",
]


def indented(text: str) -> list[str]:
    return [f"  {line}" for line in text.splitlines()]


def pr_state(branch: str) -> str:
    """The PR's state from gh; NONE when gh can't tell (fails closed, like legacy)."""
    r = subprocess.run(
        ["gh", "pr", "view", branch, "--json", "state", "-q", ".state"],
        capture_output=True,
        text=True,
        check=False,
    )
    return r.stdout.rstrip("\n") if r.returncode == 0 else "NONE"


def push_problems(branch: str) -> list[str]:
    if gitutil.run_git("rev-parse", "--verify", "--quiet", f"origin/{branch}").returncode != 0:
        return [f"branch '{branch}' has not been pushed to origin"]
    fetch = gitutil.run_git("fetch", "--quiet", "origin", branch)
    if fetch.returncode != 0:  # legacy ignored this silently; the check below still runs
        print(
            f"warning: could not fetch {branch} from origin: {fetch.stderr.strip()}",
            file=sys.stderr,
        )
    ahead = gitutil.git("log", "--oneline", f"origin/{branch}..{branch}")
    return ["unpushed commits:", *indented(ahead)] if ahead else []


def sort_ignored(wt: Path) -> tuple[list[str], list[str]]:
    """Split ignored paths into (symlinks to remove, paths that block removal)."""
    allowed = config.cfg_all("cleanup.allowIgnored", DEFAULT_ALLOWED_IGNORED)
    links, blocked = [], []
    for entry in gitutil.git("status", "--short", "--ignored").splitlines():
        if not entry.startswith("!! "):
            continue
        rel = entry.removeprefix("!! ")
        if (wt / rel.rstrip("/")).is_symlink():
            links.append(rel.rstrip("/"))
        elif not any(f"/{a}" in f"/{rel}" for a in allowed):
            blocked.append(rel)
    return links, blocked


def main(argv: list[str], prog: str = "wt-done") -> int:
    check_only = bool(argv) and argv[0] == "--check"
    gitutil.require_git_repo()
    if not gitutil.in_linked_worktree():
        raise AgtError("this is the main checkout; wt-done only removes linked worktrees")

    wt = gitutil.toplevel()
    main_dir = gitutil.main_checkout()
    branch = gitutil.current_branch()
    if not branch:
        raise AgtError("HEAD is detached")
    os.chdir(wt)  # git status paths below are relative to the worktree root

    failed = False

    def problem(lines: list[str]) -> None:
        nonlocal failed
        if lines:
            failed = True
            print(f"FAIL: {lines[0]}")
            for line in lines[1:]:
                print(line)

    if gitutil.git("status", "--porcelain"):
        problem(["uncommitted or untracked files:", *indented(gitutil.git("status", "--short"))])
    problem(push_problems(branch))
    if shutil.which("gh") is None:
        problem(["gh not installed; cannot confirm the PR exists"])
    elif (state := pr_state(branch)) not in ("OPEN", "MERGED"):
        problem([f"PR for '{branch}' is {state} (need OPEN or MERGED)"])
    links, blocked = sort_ignored(wt)
    if blocked:
        problem(
            [
                "ignored files that would be deleted (move them or add to cleanup.allowIgnored):",
                *(f"  {b}" for b in blocked),
            ]
        )

    if failed:
        print(f"\nNot removing {wt}.")
        return 1

    print(f"Checks passed for {wt} (branch {branch}).")
    if links:
        print(f"Symlinks to remove: {' '.join(links)}")
    if check_only:
        print("--check: nothing changed.")
        return 0

    for link in links:  # unlink only, so link targets survive
        (wt / link).unlink()
    os.chdir(main_dir)
    gitutil.git("-C", str(main_dir), "worktree", "remove", str(wt))
    gitutil.git("-C", str(main_dir), "worktree", "prune")

    print(f"Removed worktree {wt}. Kept branch {branch}.")
    print(f"For follow-up changes:  wt-resume {branch}")
    return 0
