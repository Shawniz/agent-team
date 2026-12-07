"""Path globs as used in .agentconfig (pr.exclude, protected.path).

A pattern matches a path, or the path's basename, with fnmatch rules where `*` also
matches `/` (like bash [[ == ]]): `docs/*` covers `docs/a/b.md`, `*.lock` any lockfile.
"""

from __future__ import annotations

import posixpath
from fnmatch import fnmatchcase


def first_match(path: str, patterns: list[str]) -> str | None:
    """The first pattern that matches `path` or its basename, or None."""
    name = posixpath.basename(path)
    for pattern in patterns:
        if fnmatchcase(path, pattern) or fnmatchcase(name, pattern):
            return pattern
    return None
