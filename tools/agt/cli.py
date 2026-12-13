"""The `agt` command line: one entry point, one subcommand per job.

Each command is a module with `main(argv, prog) -> int`. The ported commands are also
installed under their old names (`issue-lint`, ...) so skills and hooks keep working.
"""

from __future__ import annotations

import argparse
import importlib
import sys
from collections.abc import Callable
from importlib.metadata import version

from agt import version_check
from agt.errors import AgtError

# name -> (module, one-line help)
COMMANDS: dict[str, tuple[str, str]] = {
    "as": ("agt.as_role", "run a command as a role's bot (lead, engineer, reviewer)"),
    "ask-lead": ("agt.ask_lead", "post an engineer's comment for the lead (wakes the lead)"),
    "claim": ("agt.claim", "claim an issue for an engineer (the in-progress:<engineer> label)"),
    "doctor": ("agt.doctor", "report what's missing or misconfigured for a project"),
    "events": ("agt.events", "list the watcher's pending events for the lead, or ack them"),
    "escalate": ("agt.escalate", "hand a decision to the owner (needs-owner + comment + banner)"),
    "handoff": ("agt.handoff", "hand a merge-ready PR to the owner (summary + banner)"),
    "guard": ("agt.guard", "Claude Code hook: refuse recursive deletes outside the session"),
    "install": ("agt.install", "link the team's skills into the Claude and Codex skill folders"),
    "issue-lint": ("agt.issue_lint", "check an issue against the quality bar"),
    "protected": ("agt.protected", "fail if any file is under a protected path"),
    "pr-issue": ("agt.pr_issue", "fail unless a PR links the issue it closes"),
    "launch": ("agt.launch", "start an engineer session on an issue (claim, worktree, Claude)"),
    "pause": ("agt.pause", "stop new launches for a repo (running sessions carry on)"),
    "pr-size": ("agt.pr_size", "fail if the branch diff is over the line budget"),
    "pr-update": ("agt.pr_update", "say if a PR's new head only merges its base in"),
    "release": ("agt.release", "remove an issue's in-progress:* claim"),
    "resume": ("agt.resume", "allow launches for a repo again after `agt pause`"),
    "routine": ("agt.routine", "exit 0 if an issue's work is routine; else print why"),
    "run-checks": ("agt.run_checks", "run the project's checks from .agentconfig"),
    "version-check": ("agt.version_check", "fail if agt doesn't match .agentconfig agt.version"),
    "watch": ("agt.watch", "poll GitHub and queue what needs the lead (foreground)"),
    "wt-done": ("agt.wt_done", "remove this session's worktree once nothing would be lost"),
    "setup": ("agt.setup", "configure a project repo for the team (idempotent)"),
    "wt-check": ("agt.wt_check", "confirm this session is in its own clean worktree"),
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="agt", description=__doc__)
    parser.add_argument("--version", action="version", version=f"agt {version('agt')}")
    sub = parser.add_subparsers(dest="command", metavar="<command>", required=True)
    for name, (_, help_text) in COMMANDS.items():
        sub.add_parser(name, help=help_text, add_help=False)
    return parser


# The legacy names, also installed as their own console scripts (SPEC 5).
ALIASES = ("issue-lint", "pr-size", "run-checks", "wt-check", "wt-done")

# Commands that skip the pin check: version-check reports the pin itself; install, setup and
# doctor don't act on the project in the current folder, so its pin says nothing about them;
# guard must never fail open (a hook that errors lets the command through).
UNPINNED = {"doctor", "guard", "install", "setup", "version-check"}


def run_command(name: str, argv: list[str], prog: str) -> int:
    module = importlib.import_module(COMMANDS[name][0])

    def handler() -> int:
        if name not in UNPINNED:
            version_check.check(required=False)
        return module.main(argv, prog=prog)

    return guarded(handler)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in COMMANDS:
        return run_command(argv[0], argv[1:], prog=f"agt {argv[0]}")
    build_parser().parse_args(argv)  # --version, --help, or a usage error (exit 2)
    raise AssertionError("argparse returned without a command")


def guarded(handler: Callable[[], int]) -> int:
    """Run a command handler, reporting AgtError as `error: <message>` with its exit code."""
    try:
        return handler()
    except AgtError as e:
        print(f"error: {e}", file=sys.stderr)
        return e.code


def _alias(name: str) -> Callable[[], int]:
    def entry() -> int:
        return run_command(name, sys.argv[1:], prog=name)

    return entry


issue_lint = _alias("issue-lint")
pr_size = _alias("pr-size")
run_checks = _alias("run-checks")
wt_check = _alias("wt-check")
wt_done = _alias("wt-done")
