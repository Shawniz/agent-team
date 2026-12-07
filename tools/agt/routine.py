"""routine: exit 0 if an issue's work is routine (SPEC 4.4); else print why.

    agt routine <issue> [--paths <file>...]

Routine means all of: the issue is labelled `ready`; its size estimate is within pr.maxLines;
the planned change touches no dependency file (so adds no dependencies) and no protected path.
The planned files are --paths, or else the files the size estimate names (`<file> <n>`).
<issue> is a number (in the origin remote's repo) or owner/name#number.
"""

from __future__ import annotations

import argparse
import re

from agt import config, github, gitutil, issue_lint, paths, protected
from agt.errors import AgtError

ISSUE_ARG = re.compile(r"(?:([\w.-]+/[\w.-]+)#)?(\d+)")
PLANNED_FILE = re.compile(r"([\w./-]+)\s+~?\d+\b")


def parse_issue(arg: str) -> tuple[str, int]:
    """(owner/name, number); a bare number is in the origin remote's repo."""
    m = ISSUE_ARG.fullmatch(arg)
    if not m:
        raise AgtError(f"issue must be a number or owner/name#number, not {arg!r}", code=2)
    return m.group(1) or gitutil.github_repo(), int(m.group(2))


def planned_files(size_estimate: str) -> list[str]:
    """The `<file> <n>` entries after the total and before "Anchored to"."""
    files_part = re.split(r"anchored to", size_estimate, flags=re.I)[0].partition(":")[2]
    return PLANNED_FILE.findall(files_part)


def assess(issue: dict, planned: list[str] | None) -> list[str]:
    """Why the issue's work is not routine; empty if it is."""
    reasons = []
    if "ready" not in {label["name"].lower() for label in issue["labels"]}:
        reasons.append("not labelled ready")

    size = issue_lint.parse_sections(issue["body"] or "").get("size estimate", "")
    budget = issue_lint.load_settings(config.find_config()).budget
    if (m := issue_lint.SIZE_TOTAL.search(size)) is None:
        reasons.append("no size estimate with a total like '~180 lines'")
    elif int(m.group(1)) > budget:
        reasons.append(f"size estimate {m.group(1)} lines is over the {budget}-line budget")

    files = planned if planned is not None else planned_files(size)
    if not files:
        reasons.append("no planned files: pass --paths or name them in the size estimate")
    deps = [f for f in files if paths.first_match(f, protected.DEPENDENCY_FILES)]
    reasons += [f"{f} is a dependency file (the change may add dependencies)" for f in deps]
    rest = [f for f in files if f not in deps]
    reasons += [f"{f} is protected (matches {p})" for f, p in protected.protected_files(rest)]
    return reasons


def run(gh: github.GitHub, repo: str, number: int, planned: list[str] | None) -> int:
    issue = gh.get(f"/repos/{repo}/issues/{number}")
    if "pull_request" in issue:
        raise AgtError(f"{repo}#{number} is a pull request, not an issue")
    reasons = assess(issue, planned)
    for reason in reasons:
        print(f"NOT ROUTINE: {repo}#{number}: {reason}")
    if reasons:
        return 1
    print(f"ROUTINE: {repo}#{number}")
    return 0


def main(argv: list[str], prog: str = "agt routine") -> int:
    parser = argparse.ArgumentParser(prog=prog, description=__doc__.splitlines()[0])
    parser.add_argument("issue", help="issue number, or owner/name#number")
    parser.add_argument("--paths", nargs="+", metavar="file", help="the files the change touches")
    args = parser.parse_args(argv)
    repo, number = parse_issue(args.issue)
    return run(github.GitHub(github.token()), repo, number, args.paths)
