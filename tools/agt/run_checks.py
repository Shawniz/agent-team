"""run-checks: run the project's check commands from .agentconfig.

    run-checks          full suite   (check.command, e.g. "make check")
    run-checks --fast   quick suite  (check.fast; used by the pre-commit hook)
    run-checks --fix    auto-fix     (check.fix: formatter + linter --fix)

One command per project means skills never need to know what's in it.
Port of legacy bin/run-checks: the command replaces this process, so its exit code is ours.
"""

from __future__ import annotations

import os

from agt import config, gitutil
from agt.errors import AgtError

# flag -> (config key, message when it is unset; None means "nothing to do")
MODES = {
    "": (
        "check.command",
        "no check.command in .agentconfig; add one (e.g. command = make check)",
    ),
    "--fast": ("check.fast", None),
    "--fix": (
        "check.fix",
        "no check.fix in .agentconfig; fix failures by hand or add one (e.g. fix = make fix)",
    ),
}


def main(argv: list[str], prog: str = "run-checks") -> int:
    gitutil.require_git_repo()
    os.chdir(gitutil.toplevel())

    arg = argv[0] if argv else ""
    if arg not in MODES:
        raise AgtError(f"unknown argument: {arg} (use --fast, --fix or nothing)")
    key, missing = MODES[arg]
    cmd = config.cfg(key, "")
    if not cmd:
        if missing is None:
            return 0  # no fast check configured: nothing to do
        raise AgtError(missing)

    print(f"+ {cmd}", flush=True)
    os.execvp("bash", ["bash", "-c", cmd])
    raise AssertionError("os.execvp returned")
