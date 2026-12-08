"""How agt starts headless agent sessions: their command line and environment.

Sessions run Claude in auto mode with `agt guard` as a hook (owner's decision), and get no
personal GitHub credentials: no GH_TOKEN, an empty gh config, and git's credential helpers
for github.com cleared. So GitHub is reachable only through `agt as <role>`, which adds its
own helper and token per command.
"""

from __future__ import annotations

from pathlib import Path

from agt import guard
from agt.as_role import HELPER_KEY

PERSONAL = ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN")


def environment(base: dict[str, str], *, root: Path, state: Path) -> dict[str, str]:
    """`base` without the owner's GitHub access, with the guard's root set."""
    env = {k: v for k, v in base.items() if k not in PERSONAL}
    empty = state / "gh-none"
    empty.mkdir(parents=True, exist_ok=True)
    env["GH_CONFIG_DIR"] = str(empty)
    n = int(env.get("GIT_CONFIG_COUNT", "0"))
    env[f"GIT_CONFIG_KEY_{n}"] = HELPER_KEY
    env[f"GIT_CONFIG_VALUE_{n}"] = ""  # an empty helper clears the list
    env["GIT_CONFIG_COUNT"] = str(n + 1)
    env["AGT_GUARD_ROOT"] = str(root)
    return env


def claude_command(prompt: str, *, name: str) -> list[str]:
    return [
        "claude",
        "-p",
        prompt,
        "--permission-mode",
        "auto",
        "--settings",
        guard.settings_json(),
        "--output-format",
        "json",
        "--name",
        name,
    ]
