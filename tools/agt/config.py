"""Read .agentconfig (git-config format). Port of common.sh's cfg / cfg_all.

The file is read with `git config -f` so parsing matches git exactly. The current
worktree's .agentconfig wins; otherwise the main checkout's is used.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from agt import gitutil
from agt.errors import AgtError

# `git config --get` exits 1 when the key is absent; anything else is a real error.
_KEY_MISSING = 1


def find_config() -> Path | None:
    """The .agentconfig in effect, or None (also when not inside a git repository)."""
    if not gitutil.is_git_repo():
        return None
    for root in (gitutil.toplevel(), gitutil.main_checkout()):
        if (root / ".agentconfig").is_file():
            return root / ".agentconfig"
    return None


def read(file: Path, key: str, *, all_values: bool = False) -> list[str] | None:
    """All values of `key` in `file` (one unless all_values), or None if it is not set."""
    flag = "--get-all" if all_values else "--get"
    r = subprocess.run(
        ["git", "config", "-f", str(file), flag, key],
        capture_output=True,
        text=True,
        check=False,
    )
    if r.returncode == _KEY_MISSING:
        return None
    if r.returncode != 0:
        raise AgtError(f"cannot read {key} from {file}: {r.stderr.strip()}")
    return r.stdout.splitlines()


def cfg(key: str, default: str) -> str:
    """The value of `key`, or `default` if there is no config file or the key is unset."""
    file = find_config()
    values = read(file, key) if file else None
    return values[-1] if values else default


def cfg_all(key: str, defaults: list[str]) -> list[str]:
    """All values of a multi-valued key; `defaults` only if it is not set at all."""
    file = find_config()
    values = read(file, key, all_values=True) if file else None
    return values if values is not None else list(defaults)
