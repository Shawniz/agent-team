"""doctor: report what's missing or misconfigured for a project; changes nothing.

    agt doctor [owner/name]          (default: the origin remote's repo)

Checks the tools agents need, then everything `agt setup` manages (labels, files, rulesets),
then that the project's .agentconfig pins this agt, then that each role's GitHub App has its
key in the keychain, is installed on the repo under the installation ID in apps.toml, and has
exactly SPEC 10's permissions. Exit 1 if anything needs attention.
"""

from __future__ import annotations

import argparse
import shutil
from collections.abc import Callable
from pathlib import Path

from agt import apps, github, gitutil, install, setup, version_check
from agt.errors import AgtError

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
    pin = setup.agentconfig_pin(entry)
    if pin is None:
        print("agt.version: missing (.agentconfig pins no agt.version)")
        return False
    if not version_check.PIN.fullmatch(pin) or not version_check.matches(pin):
        print(f"agt.version: differs (pinned {pin}, installed {version_check.installed()})")
        return False
    print(f"agt.version: ok ({pin})")
    return True


def app_problem(app: apps.App, repo: str, client: Callable[[str], github.GitHub]) -> str | None:
    """What is wrong with one role's App, as `missing (...)` / `differs (...)`; None if ok."""
    if not apps.has_item(app.keychain_item):
        return f"missing (keychain item {app.keychain_item})"
    try:
        installation = apps.as_app(app, client).get(f"/repos/{repo}/installation")
    except github.GitHubError as e:
        if e.status == 404:
            return f"missing (not installed on {repo})"
        if e.status == 401:
            return f"differs (the key in {app.keychain_item} is not App {app.app_id}'s)"
        raise
    if installation["id"] != app.installation_id:
        return (
            f"differs (installation_id is {app.installation_id} in apps.toml, "
            f"{installation['id']} on GitHub)"
        )
    have, want = installation["permissions"], apps.PERMISSIONS[app.role]
    if have != want:
        diffs = [
            f"{p} {have.get(p, 'none')}, want {want.get(p, 'none')}"
            for p in sorted(have.keys() | want.keys())
            if have.get(p) != want.get(p)
        ]
        return f"differs (permissions: {'; '.join(diffs)})"
    return None


def apps_ok(
    repo: str, config: Path | None, client: Callable[[str], github.GitHub] = github.GitHub
) -> bool:
    try:
        loaded = apps.load(config)
    except AgtError as e:  # a missing or malformed apps.toml is a finding, not a crash
        print(f"apps: {e}")
        return False
    ok = True
    for role, app in loaded.items():
        problem = app_problem(app, repo, client)
        print(f"app {role}: {problem or f'ok (installation {app.installation_id} on {repo})'}")
        ok &= problem is None
    return ok


def run(
    gh: github.GitHub,
    repo: str,
    *,
    apps_config: Path | None = None,
    app_client: Callable[[str], github.GitHub] = github.GitHub,
) -> int:
    ok = setup.run(gh, repo, apply=False)
    ok &= tools_ok()
    ok &= pin_ok(gh, repo)
    ok &= apps_ok(repo, apps_config, app_client)
    ok &= install.skills_ok()
    if ok:
        print("doctor: clean")
        return 0
    print(
        f"doctor: problems found (agt setup {repo} fixes labels, files, rulesets; "
        "Apps: docs/setup.md)"
    )
    return 1


def main(argv: list[str], prog: str = "agt doctor") -> int:
    parser = argparse.ArgumentParser(prog=prog, description=__doc__.splitlines()[0])
    parser.add_argument("repo", nargs="?", help="the project repo, as owner/name")
    args = parser.parse_args(argv)
    if args.repo is not None and not setup.REPO_ARG.fullmatch(args.repo):
        parser.error(f"repo must be owner/name, not {args.repo!r}")
    return run(github.GitHub(github.token()), args.repo or gitutil.github_repo())
