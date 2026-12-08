"""as: run a command as a role's bot (SPEC 5.2, 10).

    agt as <role> [--repo owner/name] -- <command> [args...]

Mints an installation token for the role's App, limited to the repo (default: the origin
remote's), and runs the command in its place with:
- GH_TOKEN and GITHUB_TOKEN set to that token (gh and the API use it, not the owner's);
- git credentials for github.com from that token only (the user's helpers are cleared);
- git author and committer set to the bot, `<app>[bot]`.

The token lasts one hour; a longer session loses access (refreshing is phase 6's).
"""

from __future__ import annotations

import argparse
import os
import sys

from agt import apps, gitutil, setup
from agt.errors import AgtError

HELPER_KEY = "credential.https://github.com.helper"
# Answers git's `get` with the token from the environment, so it never appears in argv.
HELPER = (
    '!f() { test "$1" = get || exit 0; '
    'echo username=x-access-token; echo "password=$GH_TOKEN"; }; f'
)


def environment(ident: apps.Identity, base: dict[str, str]) -> dict[str, str]:
    """`base` plus what makes gh, the API and git act as the bot."""
    env = dict(base)
    env["GH_TOKEN"] = env["GITHUB_TOKEN"] = ident.token
    for who in ("AUTHOR", "COMMITTER"):
        env[f"GIT_{who}_NAME"] = ident.login
        env[f"GIT_{who}_EMAIL"] = ident.email
    n = int(env.get("GIT_CONFIG_COUNT", "0"))
    for i, value in enumerate(("", HELPER), start=n):  # an empty helper clears the list
        env[f"GIT_CONFIG_KEY_{i}"] = HELPER_KEY
        env[f"GIT_CONFIG_VALUE_{i}"] = value
    env["GIT_CONFIG_COUNT"] = str(n + 2)
    return env


def main(argv: list[str], prog: str = "agt as") -> int:
    parser = argparse.ArgumentParser(
        prog=prog,
        usage=f"{prog} <role> [--repo owner/name] -- <command> [args...]",
        description=__doc__.splitlines()[0],
    )
    parser.add_argument("role", choices=apps.ROLES)
    parser.add_argument("--repo", help="the repo the token is for (default: origin's)")
    if "--" not in argv:
        parser.error("put the command after --")
    split = argv.index("--")
    args = parser.parse_args(argv[:split])
    command = argv[split + 1 :]
    if not command:
        parser.error("no command after --")
    if args.repo is not None and not setup.REPO_ARG.fullmatch(args.repo):
        parser.error(f"repo must be owner/name, not {args.repo!r}")
    repo = args.repo or gitutil.github_repo()

    ident = apps.identity(args.role, repo)
    print(
        f"agt as {args.role}: {ident.login} on {repo} (token until {ident.expires_at})",
        file=sys.stderr,
    )
    try:
        os.execvpe(command[0], command, environment(ident, dict(os.environ)))
    except FileNotFoundError as e:
        raise AgtError(f"command not found: {command[0]}", 127) from e
    return 0  # reached only when exec is replaced in tests
