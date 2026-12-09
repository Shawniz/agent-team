"""pause / resume: stop or allow new launches for a repo (SPEC 7.4).

    agt pause [--repo owner/name]     no new launches; running sessions carry on
    agt resume [--repo owner/name]    allow launches again

The flag is a file in the repo's state folder (agt.state); `agt watch` and `agt launch`
check it. Resuming queues a `resumed` event, so the lead picks up work it skipped while
paused. The repo defaults to the origin remote's.
"""

from __future__ import annotations

import argparse
import time

from agt import events, gitutil, state


def run(repo: str, pause: bool) -> int:
    flag = state.repo_dir(repo) / state.PAUSE_FLAG
    if pause:
        if flag.exists():
            print(f"PAUSED: {repo} (already)")
        else:
            flag.touch()
            print(f"PAUSED: {repo}: no new launches until `agt resume`")
    elif flag.exists():
        flag.unlink()
        # Work skipped while paused is picked up when the lead handles this event.
        events.Queue(repo).add("resumed", f"resumed:{time.time_ns()}", 0)
        print(f"RESUMED: {repo}: launches allowed")
    else:
        print(f"RESUMED: {repo} (was not paused)")
    return 0


def _parse(argv: list[str], prog: str, description: str) -> str:
    parser = argparse.ArgumentParser(prog=prog, description=description)
    parser.add_argument("--repo", help="owner/name (default: the origin remote's repo)")
    args = parser.parse_args(argv)
    return args.repo or gitutil.github_repo()


def main(argv: list[str], prog: str = "agt pause") -> int:
    return run(_parse(argv, prog, "stop new launches for a repo"), pause=True)


def resume_main(argv: list[str], prog: str = "agt resume") -> int:
    return run(_parse(argv, prog, "allow launches for a repo again"), pause=False)
