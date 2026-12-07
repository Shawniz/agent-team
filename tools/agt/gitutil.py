"""Git helpers shared by the commands. Port of tools/legacy/lib/common.sh.

All functions act on the current working directory, as the legacy scripts did.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from agt import config
from agt.errors import AgtError


def run_git(*args: str) -> subprocess.CompletedProcess[str]:
    """Run git in the current directory; the caller decides what a failure means."""
    return subprocess.run(["git", *args], capture_output=True, text=True, check=False)


def git(*args: str) -> str:
    """Run git and return stdout without the trailing newline; raise AgtError on failure."""
    r = run_git(*args)
    if r.returncode != 0:
        raise AgtError(f"git {' '.join(args)} failed: {r.stderr.strip()}")
    return r.stdout.rstrip("\n")


GITHUB_REMOTE = re.compile(
    r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)"
    r"([\w.-]+/[\w.-]+?)(?:\.git)?/?"
)


def github_repo() -> str:
    """owner/name of the GitHub repo the origin remote points at."""
    url = git("remote", "get-url", "origin")
    m = GITHUB_REMOTE.fullmatch(url)
    if not m:
        raise AgtError(f"origin is not a GitHub repo: {url}")
    return m.group(1)


ISSUE_REF = re.compile(r"(?:([\w.-]+/[\w.-]+)#)?(\d+)")


def issue_ref(arg: str, what: str = "issue") -> tuple[str, int]:
    """(owner/name, number) from `N` or `owner/name#N`; a bare N is in the origin repo."""
    m = ISSUE_REF.fullmatch(arg)
    if not m:
        raise AgtError(f"{what} must be a number or owner/name#number, not {arg!r}", code=2)
    return m.group(1) or github_repo(), int(m.group(2))


def is_git_repo() -> bool:
    return run_git("rev-parse", "--show-toplevel").returncode == 0


def require_git_repo() -> None:
    if not is_git_repo():
        raise AgtError("not inside a git repository")


def toplevel() -> Path:
    """Absolute path of this worktree's top level."""
    return Path(git("rev-parse", "--show-toplevel"))


def main_checkout() -> Path:
    """Absolute path of the main checkout: the first worktree git lists."""
    for line in git("worktree", "list", "--porcelain").splitlines():
        if line.startswith("worktree "):
            return Path(line.removeprefix("worktree "))
    raise AgtError("git worktree list returned no worktrees")


def in_linked_worktree() -> bool:
    """True when the current checkout is a linked worktree, not the main one."""
    git_dir = Path(git("rev-parse", "--git-dir")).resolve()
    common_dir = Path(git("rev-parse", "--git-common-dir")).resolve()
    return git_dir != common_dir


def current_branch() -> str:
    """The checked-out branch, or "" when HEAD is detached."""
    return git("branch", "--show-current")


def expected_wt_name(branch: str) -> str:
    """The worktree folder name `wt` creates for a branch."""
    return f"{main_checkout().name}-{branch.replace('/', '-')}"


def base_branch() -> str:
    """pr.base from .agentconfig, else origin/HEAD, else main / master (remote first)."""
    if b := config.cfg("pr.base", ""):
        return b
    r = run_git("symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD")
    if r.returncode == 0:
        return r.stdout.strip()
    for b in ("origin/main", "main", "origin/master", "master"):
        if run_git("rev-parse", "--verify", "--quiet", b).returncode == 0:
            return b
    raise AgtError("cannot find a base branch; set pr.base in .agentconfig")
