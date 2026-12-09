"""protected: exit 1 if any given file matches a protected.path glob in .agentconfig.

    agt protected <file>...

A change under a protected path isn't routine (SPEC 4.4): its plan goes to the lead, who
approves it or escalates it to the owner (team/roles/). Migrations, auth, infrastructure, CI
and dependency manifests by default. Configuring any
protected.path replaces the defaults.
"""

from __future__ import annotations

import argparse

from agt import config, paths

# Dependency manifests and lockfiles: touching one may add a dependency. Always protected by
# default; `agt routine` also checks them on their own, whatever protected.path says.
DEPENDENCY_FILES = [
    "pyproject.toml",
    "uv.lock",
    "requirements*.txt",
    "package.json",
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "Cargo.toml",
    "Cargo.lock",
    "go.mod",
    "go.sum",
    "Gemfile",
    "Gemfile.lock",
]
DEFAULT_PROTECTED = [
    "migrations/*",
    "*/migrations/*",
    "auth/*",
    "*/auth/*",
    "infra/*",
    "*/infra/*",
    ".github/*",
    *DEPENDENCY_FILES,
]


def protected_files(files: list[str]) -> list[tuple[str, str]]:
    """(file, pattern) for each file under a protected path."""
    patterns = config.cfg_all("protected.path", DEFAULT_PROTECTED)
    hits = ((f, paths.first_match(f, patterns)) for f in files)
    return [(f, p) for f, p in hits if p is not None]


def main(argv: list[str], prog: str = "agt protected") -> int:
    parser = argparse.ArgumentParser(prog=prog, description=__doc__.splitlines()[0])
    parser.add_argument("files", nargs="+", metavar="file")
    args = parser.parse_args(argv)
    hits = protected_files(args.files)
    for file, pattern in hits:
        print(f"PROTECTED: {file} (matches {pattern})")
    if hits:
        return 1
    print("OK: no protected paths")
    return 0
