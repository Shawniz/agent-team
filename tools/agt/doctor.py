"""doctor: report what's missing or misconfigured for a project; changes nothing.

    agt doctor [owner/name]          (default: the origin remote's repo)

Checks the tools agents need, then everything `agt setup` manages (labels, files, rulesets),
then that the project's .agentconfig pins this agt. Exit 1 if anything needs attention.
GitHub Apps and their keys join the checks with phase 4.
"""

from __future__ import annotations

import argparse
import shutil
import tempfile
from pathlib import Path

from agt import config, github, gitutil, setup, version_check

TOOLS = ("git", "gh", "claude", "codex")


def tools_ok() -> bool:
    ok = True
    for tool in TOOLS:
        found = shutil.which(tool) is not None
        print(f"tool {tool}: {'ok' if found else 'missing'}")
        ok &= found
    return ok


def pin_ok(gh: github.GitHub, repo: str) -> bool:
    branch = gh.get(f"/repos/{repo}")["default_branch"]
    entry = setup.read_file(gh, repo, branch, ".agentconfig")
    if entry is None:
        print("agt.version: missing (no .agentconfig)")
        return False
    with tempfile.TemporaryDirectory() as tmp:
        file = Path(tmp) / ".agentconfig"
        file.write_text(setup.decoded(entry))
        values = config.read(file, "agt.version")
    if values is None:
        print("agt.version: missing (.agentconfig pins no agt.version)")
        return False
    pin = values[-1].strip()
    if not version_check.PIN.fullmatch(pin) or not version_check.matches(pin):
        print(f"agt.version: differs (pinned {pin}, installed {version_check.installed()})")
        return False
    print(f"agt.version: ok ({pin})")
    return True


def run(gh: github.GitHub, repo: str) -> int:
    ok = setup.run(gh, repo, apply=False)
    ok &= tools_ok()
    ok &= pin_ok(gh, repo)
    if ok:
        print("doctor: clean")
        return 0
    print(f"doctor: problems found (agt setup {repo} fixes labels, files, rulesets)")
    return 1


def main(argv: list[str], prog: str = "agt doctor") -> int:
    parser = argparse.ArgumentParser(prog=prog, description=__doc__.splitlines()[0])
    parser.add_argument("repo", nargs="?", help="the project repo, as owner/name")
    args = parser.parse_args(argv)
    if args.repo is not None and not setup.REPO_ARG.fullmatch(args.repo):
        parser.error(f"repo must be owner/name, not {args.repo!r}")
    return run(github.GitHub(github.token()), args.repo or gitutil.github_repo())
