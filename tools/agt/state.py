"""Per-repo state on this machine: `$XDG_STATE_HOME/agt/<owner>/<name>/` (SPEC 7).

XDG_STATE_HOME defaults to ~/.local/state. The watcher's queue, cursors and ETag cache, the
launch log and the pause flag live here; nothing here is ever committed.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from agt.errors import AgtError

REPO = re.compile(r"[\w.-]+/[\w.-]+")
PAUSE_FLAG = "paused"


def repo_dir(repo: str) -> Path:
    """The repo's state folder, created if missing."""
    if not REPO.fullmatch(repo) or any(part in (".", "..") for part in repo.split("/")):
        raise AgtError(f"repo must be owner/name, not {repo!r}", code=2)
    base = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state"
    path = Path(base) / "agt" / repo
    path.mkdir(parents=True, exist_ok=True)
    return path


def paused(repo: str) -> bool:
    """True while `agt pause` is in effect: no new launches."""
    return (repo_dir(repo) / PAUSE_FLAG).exists()
