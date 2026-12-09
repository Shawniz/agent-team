"""How agt starts headless agent sessions: their command line and environment.

Sessions run Claude in auto mode with `agt guard` as a hook (owner's decision), and get no
personal GitHub credentials: no GH_TOKEN, an empty gh config, and git's credential helpers
for github.com cleared. So GitHub is reachable only through `agt as <role>`, which adds its
own helper and token per command. A `gh` stand-in first on PATH runs the real gh through
`agt as <role>` (or directly when `agt as` already set GH_TOKEN), so the skills' plain
`gh` reads act as the session's bot too.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from agt import guard
from agt.as_role import HELPER_KEY
from agt.errors import AgtError

PERSONAL = ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN")


GH_STANDIN = """#!/bin/sh
# agt: gh for a {role} session. GH_TOKEN is set only by `agt as`.
[ -n "$GH_TOKEN" ] && exec {gh} "$@"
exec agt as {role} -- {gh} "$@"
"""


def environment(
    base: dict[str, str],
    *,
    role: str,
    root: Path,
    state: Path,
    author: tuple[str, str] | None = None,
) -> dict[str, str]:
    """`base` without the owner's GitHub access, gh acting as `role`, the guard's root set.

    Inherited git author/committer settings are dropped (a launch run under `agt as lead`
    would pass on the lead's); with `author` (login, email) commits are the role's bot's.
    """
    gh = shutil.which("gh", path=base.get("PATH"))
    if gh is None:
        raise AgtError("gh not found on PATH: sessions need the GitHub CLI")
    standin = state / f"bin-{role}"
    standin.mkdir(parents=True, exist_ok=True)
    (standin / "gh").write_text(GH_STANDIN.format(role=role, gh=gh))
    (standin / "gh").chmod(0o755)
    env = {
        k: v
        for k, v in base.items()
        if k not in PERSONAL and not k.startswith(("GIT_AUTHOR_", "GIT_COMMITTER_"))
    }
    if author:
        for who in ("AUTHOR", "COMMITTER"):
            env[f"GIT_{who}_NAME"], env[f"GIT_{who}_EMAIL"] = author
    env["PATH"] = f"{standin}:{base.get('PATH', '')}"
    empty = state / "gh-none"
    empty.mkdir(parents=True, exist_ok=True)
    env["GH_CONFIG_DIR"] = str(empty)
    n = int(env.get("GIT_CONFIG_COUNT", "0"))
    env[f"GIT_CONFIG_KEY_{n}"] = HELPER_KEY
    env[f"GIT_CONFIG_VALUE_{n}"] = ""  # an empty helper clears the list
    env["GIT_CONFIG_COUNT"] = str(n + 1)
    env["AGT_GUARD_ROOT"] = str(root)
    return env


def codex_command(prompt: str, *, cwd: Path, last: Path) -> list[str]:
    """Codex headless in its OS sandbox: writes only in `cwd` (and temp), network on.

    Its final message goes to `last`, which exists only if the session finished.
    """
    return [
        "codex",
        "exec",
        "--sandbox",
        "workspace-write",
        "-c",
        "sandbox_workspace_write.network_access=true",
        "--cd",
        str(cwd),
        "--output-last-message",
        str(last),
        prompt,
    ]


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
