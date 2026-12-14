"""launch: start an engineer or reviewer session (SPEC 7.3, 7.4).

    agt launch engineer <issue> [resume|pr-feedback|update]
    agt launch reviewer <pr> [--again]

New work: the issue must be labelled `ready`; launch picks a free engineer name (`eng-1`,
`eng-2`, ...), claims the issue for it (`agt claim`), creates branch `issue-<N>-<slug>`
from the base branch in a worktree next to the main checkout (as `wt` does), and starts
`claude -p "/work-issue <N>"` there in the background (agt.session: auto mode, agt guard,
gh as the engineer's bot). `resume`, `pr-feedback` and `update` (the PR conflicts with its
base) restart the issue's claimed engineer in its existing branch and worktree. Commits in
the session are the engineer bot's.

Reviewer: fetches the PR's head and its base branch (so `origin/<base>` is current for
`agt pr-update`: the sandbox can't write the worktree's git data, so the session can't fetch),
checks out the head SHA, detached, in a worktree `<main>-review-<N>`
(reused and moved on a re-review) and starts `codex exec "$review-pr <N>"` there in the
background, in Codex's workspace-write sandbox with network (writes outside the worktree
and temp folders are refused by the OS). One reviewer per PR at a time; no other limit.
A head SHA with a verdict already (`Review of <sha>:`), or being reviewed now, is NOT NEEDED
(exit 0, nothing started); `--again` reviews it again, after the lead overrules a finding.

Refused (exit 1, nothing changed) while paused (`agt pause`), at `team.maxEngineers` live
engineer sessions (default 1), when the issue's session is already running, or while the
issue (engineer) or PR (reviewer) is labelled `needs-owner`: escalated work waits for the owner.
New work on an issue GitHub marks blocked by an open issue is BLOCKED (exit 1, not claimed);
it's started once the blocker closes. Restarting work already begun isn't held back.
A launch refused only because the issue's or PR's session is still running is kept in
`<state>/waiting.json`; `agt watch` starts it once that session ends (agt.revive).
Each launch is a JSON line in `<state>/launches.log`; the session's output goes to
`<state>/sessions/`. `agt watch` removes a PR's review worktree when the PR closes.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from agt import apps, claim, config, github, gitutil, session, state
from agt.errors import AgtError
from agt.handoff import VERDICT

MODES = ("resume", "pr-feedback", "update")
LOG = "launches.log"
WAITING = "waiting.json"


def _waiting_file(repo: str) -> Path:
    return state.repo_dir(repo) / WAITING


def waiting(repo: str) -> list[dict]:
    """Launches waiting for a running session of the same issue or PR to end."""
    path = _waiting_file(repo)
    return json.loads(path.read_text()) if path.exists() else []


def _save_waiting(repo: str, items: list[dict]) -> None:
    _waiting_file(repo).write_text(json.dumps(items))


def wait_for(repo: str, role: str, number: int, mode: str | None) -> None:
    """Keep a refused launch until its issue's or PR's session ends; the latest wins."""
    items = [w for w in waiting(repo) if (w["role"], w["number"]) != (role, number)]
    _save_waiting(repo, [*items, {"role": role, "number": number, "mode": mode}])


def stop_waiting(repo: str, role: str, number: int) -> None:
    items = waiting(repo)
    _save_waiting(repo, [w for w in items if (w["role"], w["number"]) != (role, number)])


def alive(pid: int, program: str = "claude") -> bool:
    """True if `pid` is a running `program` process (not a reused pid)."""
    r = subprocess.run(["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True)
    return r.returncode == 0 and program in r.stdout


class Launches:
    """The launch log: one JSON object per line."""

    def __init__(self, repo: str, *, alive: Callable[[int, str], bool] = alive) -> None:
        self.path = state.repo_dir(repo) / LOG
        self._alive = alive

    def entries(self) -> list[dict]:
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text().splitlines() if line]

    def is_alive(self, entry: dict) -> bool:
        return self._alive(entry["pid"], entry.get("program", "claude"))

    def live(self, role: str) -> list[dict]:
        return [
            e
            for e in self.entries()
            if e["role"] == role and self._alive(e["pid"], e.get("program", "claude"))
        ]

    def record(self, entry: dict) -> None:
        with self.path.open("a") as f:
            f.write(json.dumps(entry) + "\n")


def last_message(log: Path) -> Path:
    return log.with_suffix(".last")


def finished(entry: dict) -> bool:
    """True if the session's log shows it ended by itself, successfully.

    Claude (`--output-format json`) ends its output with a result object; Codex writes its
    last message to a file only when it completes.
    """
    log = Path(entry["log"])
    if entry.get("program", "claude") == "codex":
        last = last_message(log)
        return last.exists() and last.stat().st_size > 0
    lines = log.read_text().strip().splitlines() if log.exists() else []
    try:
        result = json.loads(lines[-1]) if lines else {}
    except ValueError:
        return False
    return (
        isinstance(result, dict) and result.get("type") == "result" and not result.get("is_error")
    )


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


def waiting_on_owner(item: dict, number: int) -> bool:
    """True, with the refusal printed, if the issue or PR is escalated to the owner."""
    if any(lab["name"].lower() == "needs-owner" for lab in item.get("labels", [])):
        print(f"REFUSED: #{number} is waiting on the owner (needs-owner)")
        return True
    return False


def engineer(
    gh: github.GitHub,
    repo: str,
    number: int,
    mode: str | None,
    *,
    start: Callable[..., subprocess.Popen] = subprocess.Popen,
    launches: Launches | None = None,
    identity: Callable[[str, str], apps.Identity] = apps.identity,
    auto: bool = False,
) -> int:
    launches = launches or Launches(repo)
    if state.paused(repo):
        print(f"REFUSED: {repo} is paused (`agt resume` to allow launches)")
        return 1
    live = launches.live("engineer")
    if any(e["number"] == number for e in live):
        wait_for(repo, "engineer", number, mode)
        print(
            f"REFUSED: an engineer session for #{number} is already running; "
            "agt watch starts it when that session ends"
        )
        return 1
    limit = int(config.cfg("team.maxEngineers", "1"))
    if len(live) >= limit:
        print(f"REFUSED: {len(live)} engineer session(s) running; team.maxEngineers is {limit}")
        return 1
    issue = gh.get(f"/repos/{repo}/issues/{number}")
    labels = {lab["name"].lower() for lab in issue["labels"]}
    if waiting_on_owner(issue, number):
        return 1
    holders = claim.holders(issue["labels"])
    branch = _existing_branch(number)

    def launch_in(path_for: Callable[[str], Path], branch: str, name: str) -> int:
        path = path_for(branch)
        bot = identity("engineer", repo)  # its commits are the engineer bot's
        job = {"role": "engineer", "number": number, "mode": mode, "name": name, "branch": branch}
        job["auto"] = auto  # restarted by the watcher, not asked for
        prompt = f"/work-issue {number}{' ' + mode if mode else ''}\n\n"
        prompt += f"You are engineer {name}: your claim label is in-progress:{name}."
        claude = session.claude_command(prompt, name=f"agt {name} #{number}")
        what = f"{name} on {mode} of #{number}" if mode else f"{name} on #{number}"
        author = (bot.login, bot.email)
        return _start(repo, Session(job, lambda log: claude, path, author, what), start, launches)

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
    if issue.get("issue_dependencies_summary", {}).get("blocked_by"):  # open blockers only
        path = f"/repos/{repo}/issues/{number}/dependencies/blocked_by"
        open_ = [f"#{i['number']}" for i in gh.paginate(path) if i["state"] == "open"]
        print(f"BLOCKED: #{number} waits on {', '.join(open_)} (GitHub's blocked-by)")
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


def reviewer(
    gh: github.GitHub,
    repo: str,
    number: int,
    *,
    start: Callable[..., subprocess.Popen] = subprocess.Popen,
    launches: Launches | None = None,
    auto: bool = False,
    again: bool = False,
) -> int:
    launches = launches or Launches(repo)
    if state.paused(repo):
        print(f"REFUSED: {repo} is paused (`agt resume` to allow launches)")
        return 1
    pr = gh.get(f"/repos/{repo}/pulls/{number}")
    if pr["state"] != "open":
        print(f"REFUSED: #{number} is {pr['state']}")
        return 1
    if waiting_on_owner(pr, number):
        return 1
    sha = pr["head"]["sha"]
    running = [e for e in launches.live("reviewer") if e["number"] == number]
    if any(e.get("sha") == sha for e in running) and not again:
        print(f"NOT NEEDED: a reviewer is already reviewing #{number} at {sha[:7]}")
        return 0
    if running:
        wait_for(repo, "reviewer", number, "again" if again else None)
        print(
            f"REFUSED: a reviewer session for #{number} is already running; "
            "agt watch starts it when that session ends"
        )
        return 1
    comments = gh.paginate(f"/repos/{repo}/issues/{number}/comments")
    if not again and any(c["body"].startswith(f"{VERDICT}{sha}:") for c in comments):
        print(f"NOT NEEDED: #{number} at {sha[:7]} is already reviewed (`--again` to redo it)")
        return 0
    main = str(gitutil.main_checkout())
    base = pr["base"]["ref"]  # current for `agt pr-update`, which can't fetch in the sandbox
    gitutil.git("-C", main, "fetch", "-q", "origin", f"pull/{number}/head", base)
    path = review_worktree(number)
    if path.is_dir():
        gitutil.git("-C", str(path), "checkout", "-q", "--detach", sha)
    else:
        gitutil.git("-C", main, "worktree", "add", "-q", "--detach", str(path), sha)
    job = {"role": "reviewer", "number": number, "sha": sha, "program": "codex", "auto": auto}

    def cmd(log: Path) -> list[str]:
        return session.codex_command(f"$review-pr {number}", cwd=path, last=last_message(log))

    return _start(
        repo, Session(job, cmd, path, None, f"on #{number} at {sha[:7]}"), start, launches
    )


def review_worktree(number: int) -> Path:
    main = gitutil.main_checkout()
    return main.parent / f"{main.name}-review-{number}"


def remove_review_worktree(number: int) -> None:
    """Remove a closed PR's review worktree; one with changes in it is kept and reported."""
    path = review_worktree(number)
    if not path.is_dir():
        return
    r = gitutil.run_git("-C", str(gitutil.main_checkout()), "worktree", "remove", str(path))
    if r.returncode == 0:
        print(f"REMOVED: review worktree for #{number} ({path})", flush=True)
    else:
        print(f"KEPT: review worktree for #{number} ({path}): {r.stderr.strip()}", flush=True)


@dataclass
class Session:
    """One session to start: its log entry, command, folder, git author and description."""

    job: dict
    cmd: Callable[[Path], list[str]]  # given the session's log file
    path: Path
    author: tuple[str, str] | None
    what: str


def _start(
    repo: str, s: Session, start: Callable[..., subprocess.Popen], launches: Launches
) -> int:
    job, path, author = s.job, s.path, s.author
    role, n = job["role"], job["number"]
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    sessions = state.repo_dir(repo) / "sessions"
    sessions.mkdir(exist_ok=True)
    log = sessions / f"{stamp}-{job.get('name', role)}-{n}.log"
    env = session.environment(
        dict(os.environ), role=role, root=path, state=state.repo_dir(repo), author=author
    )
    with log.open("w") as out:  # the session writes to its own copy
        proc = start(
            s.cmd(log),
            cwd=path,
            env=env,
            stdout=out,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            start_new_session=True,  # outlives the lead that launched it
        )
    launches.record({**job, "at": stamp, "pid": proc.pid, "worktree": str(path), "log": str(log)})
    print(f"LAUNCHED: {role} {s.what} (pid {proc.pid}, {path}, log {log})")
    return 0


def main(argv: list[str], prog: str = "agt launch") -> int:
    parser = argparse.ArgumentParser(prog=prog, description="start an engineer or reviewer")
    sub = parser.add_subparsers(dest="role", required=True)
    eng = sub.add_parser("engineer", help="start work-issue on an issue")
    eng.add_argument("issue", help="issue number, or owner/name#number")
    eng.add_argument("mode", nargs="?", choices=MODES)
    rev = sub.add_parser("reviewer", help="start review-pr (Codex) on a PR")
    rev.add_argument("pr", help="pull request number, or owner/name#number")
    rev.add_argument("--again", action="store_true", help="review a reviewed head SHA again")
    args = parser.parse_args(argv)
    gh = github.GitHub(github.token())
    if args.role == "reviewer":
        repo, number = gitutil.issue_ref(args.pr, what="pull request")
        return reviewer(gh, repo, number, again=args.again)
    repo, number = gitutil.issue_ref(args.issue)
    return engineer(gh, repo, number, args.mode)
