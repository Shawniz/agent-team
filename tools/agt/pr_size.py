"""pr-size: fail if this branch's diff against the base is over the line budget.

    pr-size [--base <ref>]

Counts added + deleted lines, skipping paths matched by pr.exclude and binary files.
Budget: pr.maxLines in .agentconfig (default 500). Port of legacy bin/pr-size.
"""

from __future__ import annotations

from agt import config, gitutil, paths
from agt.errors import AgtError

DEFAULT_EXCLUDES = [
    "*.lock",
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "poetry.lock",
    "uv.lock",
    "Cargo.lock",
    "go.sum",
    "*.min.js",
    "*.snap",
]
SHOWN = 10


def parse_args(argv: list[str]) -> str:
    base = ""
    args = list(argv)
    while args:
        arg = args.pop(0)
        if arg != "--base":
            raise AgtError(f"unknown argument: {arg}")
        if not args:
            raise AgtError("--base needs a ref")
        base = args.pop(0)
    return base


def main(argv: list[str], prog: str = "pr-size") -> int:
    gitutil.require_git_repo()
    base = parse_args(argv) or gitutil.base_branch()
    limit = int(config.cfg("pr.maxLines", "500"))
    patterns = config.cfg_all("pr.exclude", DEFAULT_EXCLUDES)

    total = 0
    skipped = 0
    counted: list[tuple[int, str]] = []
    for line in gitutil.git("diff", "--numstat", f"{base}...HEAD").splitlines():
        added, deleted, path = line.split("\t", 2)
        if paths.first_match(path, patterns) or added == "-":  # "-" marks a binary file
            skipped += 1
            continue
        n = int(added) + int(deleted)
        total += n
        counted.append((n, f"{n:6d}  {path}"))

    print(f"Diff vs {base}: {total} lines changed (limit {limit}; {skipped} excluded/binary files)")
    for _, row in sorted(counted, reverse=True)[:SHOWN]:  # as `sort -rn | head -10`
        print(row)

    if total > limit:
        print()
        print(f"OVER BUDGET by {total - limit} lines. Split the work before opening a PR.")
        return 1
    print("OK")
    return 0
