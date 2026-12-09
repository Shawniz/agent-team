"""launch: start an engineer session on an issue (SPEC 7.3, 7.4).

    agt launch engineer <issue> [resume|pr-feedback]

New work: the issue must be labelled `ready`; launch picks a free engineer name (`eng-1`,
`eng-2`, ...), claims the issue for it (`agt claim`), creates branch `issue-<N>-<slug>`
from the base branch in a worktree next to the main checkout (as `wt` does), and starts
`claude -p "/work-issue <N>"` there in the background (agt.session: auto mode, agt guard,
gh as the engineer's bot). `resume` and `pr-feedback` restart the issue's claimed engineer
in its existing branch and worktree. Commits in the session are the engineer bot's.

Refused (exit 1, nothing changed) while paused (`agt pause`), at `team.maxEngineers` live
engineer sessions (default 1), or when the issue's session is already running. Each launch
is a JSON line in `<state>/launches.log`; the session's output goes to `<state>/sessions/`.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import time
from collections.abc import Callable
from pathlib import Path

from agt import apps, claim, config, github, gitutil, session, state
from agt.errors import AgtError

MODES = ("resume", "pr-feedback")
LOG = "launches.log"


def alive(pid: int) -> bool:
    """True if `pid` is a running Claude process (not a reused pid)."""
    r = subprocess.run(["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True)
    return r.returncode == 0 and "claude" in r.stdout


class Launches:
    """The launch log: one JSON object per line."""

    def __init__(self, repo: str, *, alive: Callable[[int], bool] = alive) -> None:
        self.path = state.repo_dir(repo) / LOG
        self._alive = alive

    def entries(self) -> list[dict]:
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text().splitlines() if line]

    def live(self, role: str) -> list[dict]:
        return [e for e in self.entries() if e["role"] == role and self._alive(e["pid"])]

    def record(self, entry: dict) -> None:
        with self.path.open("a") as f:
            f.write(json.dumps(entry) + "\n")


def slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40].rstrip("-") or "work"


def _worktree_dir(branch: str) -> Path:
    main = gitutil.main_checkout()
    return main.parent / gitutil.expected_wt_name(branch)


def _existing_branch(number: int) -> str | None:
    main = str(gitutil.main_checkout())
    gitutil.git("-C", main, "fetch", "-q", "origin")
    pattern = f"issue-{number}-*"
    local = gitutil.git("-C", main, "branch", "--list", pattern, "--format=%(refname:short)")
    remote = gitutil.git(
        "-C", main, "branch", "-r", "--list", f"origin/{pattern}", "--format=%(refname:short)"
    )
    names = sorted(set(local.split()) | {b.removeprefix("origin/") for b in remote.split()})
    if len(names) > 1:
        raise AgtError(f"several branches for #{number}: {', '.join(names)}; remove the extras")
    return names[0] if names else None


def _new_worktree(branch: str) -> Path:
    main, path = str(gitutil.main_checkout()), _worktree_dir(branch)
    if path.exists():
        raise AgtError(f"{path} already exists; remove it or use resume")
    gitutil.git("-C", main, "fetch", "-q", "origin")
    gitutil.git("-C", main, "worktree", "add", "-q", str(path), "-b", branch, gitutil.base_branch())
    return path


def _resume_worktree(branch: str) -> Path:
    path = _worktree_dir(branch)
    if path.is_dir():
        return path
    main = str(gitutil.main_checkout())
    has_local = gitutil.run_git("-C", main, "rev-parse", "--verify", "--quiet", branch)
    if has_local.returncode == 0:
        gitutil.git("-C", main, "worktree", "add", "-q", str(path), branch)
    else:
        gitutil.git(
            "-C",
            main,
            "worktree",
            "add",
            "-q",
            "--track",
            "-b",
            branch,
            str(path),
            f"origin/{branch}",
        )
    return path


def engineer(
    gh: github.GitHub,
    repo: str,
    number: int,
    mode: str | None,
    *,
    start: Callable[..., subprocess.Popen] = subprocess.Popen,
    launches: Launches | None = None,
    identity: Callable[[str, str], apps.Identity] = apps.identity,
) -> int:
    launches = launches or Launches(repo)
    if state.paused(repo):
        print(f"REFUSED: {repo} is paused (`agt resume` to allow launches)")
        return 1
    live = launches.live("engineer")
    if any(e["number"] == number for e in live):
        print(f"REFUSED: an engineer session for #{number} is already running")
        return 1
    limit = int(config.cfg("team.maxEngineers", "1"))
    if len(live) >= limit:
        print(f"REFUSED: {len(live)} engineer session(s) running; team.maxEngineers is {limit}")
        return 1
    issue = gh.get(f"/repos/{repo}/issues/{number}")
    labels = {lab["name"].lower() for lab in issue["labels"]}
    holders = claim.holders(issue["labels"])
    branch = _existing_branch(number)

    def launch_in(path_for: Callable[[str], Path], branch: str, name: str) -> int:
        path = path_for(branch)
        bot = identity("engineer", repo)  # its commits are the engineer bot's
        job = {"role": "engineer", "number": number, "mode": mode, "name": name, "branch": branch}
        return _start(repo, job, path, (bot.login, bot.email), start, launches)

    if mode is not None:
        if len(holders) != 1:
            print(f"REFUSED: #{number} has no single claim to {mode} ({holders or 'none'})")
            return 1
        if branch is None:
            raise AgtError(f"#{number} has no issue-{number}-* branch to {mode}")
        return launch_in(_resume_worktree, branch, holders[0])
    if "ready" not in labels:
        print(f"REFUSED: #{number} is not labelled ready")
        return 1
    taken = {e["name"] for e in live}
    name = next(f"eng-{k}" for k in range(1, limit + 2) if f"eng-{k}" not in taken)
    if claim.claim(gh, repo, number, name) != 0:
        return 1
    try:
        if branch:  # started before (a session died before its first resume)
            return launch_in(_resume_worktree, branch, name)
        return launch_in(_new_worktree, f"issue-{number}-{slug(issue['title'])}", name)
    except (AgtError, OSError):
        claim.release(gh, repo, number)  # no session would ever work on this claim
        raise


def _start(
    repo: str,
    job: dict,
    path: Path,
    author: tuple[str, str],
    start: Callable[..., subprocess.Popen],
    launches: Launches,
) -> int:
    n, name, mode = job["number"], job["name"], job["mode"]
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    sessions = state.repo_dir(repo) / "sessions"
    sessions.mkdir(exist_ok=True)
    log = sessions / f"{stamp}-{name}-{n}.json"
    prompt = f"/work-issue {n}{' ' + mode if mode else ''}\n\n"
    prompt += f"You are engineer {name}: your claim label is in-progress:{name}."
    env = session.environment(
        dict(os.environ), role="engineer", root=path, state=state.repo_dir(repo), author=author
    )
    with log.open("w") as out:  # the session writes to its own copy
        proc = start(
            session.claude_command(prompt, name=f"agt {name} #{n}"),
            cwd=path,
            env=env,
            stdout=out,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            start_new_session=True,  # outlives the lead that launched it
        )
    launches.record({**job, "at": stamp, "pid": proc.pid, "worktree": str(path), "log": str(log)})
    what = f"{mode} of #{n}" if mode else f"#{n}"
    print(f"LAUNCHED: engineer {name} on {what} (pid {proc.pid}, {path}, log {log})")
    return 0


def main(argv: list[str], prog: str = "agt launch") -> int:
    parser = argparse.ArgumentParser(prog=prog, description="start an engineer session")
    sub = parser.add_subparsers(dest="role", required=True)
    eng = sub.add_parser("engineer", help="start work-issue on an issue")
    eng.add_argument("issue", help="issue number, or owner/name#number")
    eng.add_argument("mode", nargs="?", choices=MODES)
    args = parser.parse_args(argv)
    repo, number = gitutil.issue_ref(args.issue)
    return engineer(github.GitHub(github.token()), repo, number, args.mode)
