"""setup: configure a project repo for the team, idempotently (SPEC 9).

    agt setup <owner/repo>

Each step reports created / updated / unchanged; running it again changes nothing.
Steps: labels; files committed to the default branch: the issue forms (kept in step with
agt's templates) and .agentconfig (pinned to this agt; never overwritten); then the rulesets
(agt.rulesets). Rulesets come last: once they're on, the branch takes no direct commits.
"""

from __future__ import annotations

import argparse
import base64
import re
from importlib.resources import files
from urllib.parse import quote

from agt import github, rulesets, version_check
from agt.steps import report

# (name, color, description); GitHub returns colors in lowercase.
# in-progress:<engineer> is created by `agt claim`.
LABELS = [
    ("needs-triage", "fbca04", "Filed by hand; not yet through draft-issue"),
    ("needs-info", "d93f0b", "Blocked on open questions"),
    ("ready", "0e8a16", "Passes issue-lint; can be built"),
    ("agent-filed", "c5def5", "Filed by an agent"),
    ("needs-owner", "b60205", "Waiting for the owner's decision"),
]
# (path in the project, template under agt/templates, overwrite if different)
FILES = [
    (".github/ISSUE_TEMPLATE/bug.yml", "ISSUE_TEMPLATE/bug.yml", True),
    (".github/ISSUE_TEMPLATE/feature.yml", "ISSUE_TEMPLATE/feature.yml", True),
    (".github/ISSUE_TEMPLATE/config.yml", "ISSUE_TEMPLATE/config.yml", True),
    (".agentconfig", "agentconfig", False),  # the project's own settings once written
]
PIN_LINE = re.compile(r"^(\tversion = )\S+", re.M)
REPO_ARG = re.compile(r"[\w.-]+/[\w.-]+")


def label_path(repo: str, name: str) -> str:
    return f"/repos/{repo}/labels/{quote(name, safe='')}"


def ensure_labels(gh: github.GitHub, repo: str, *, apply: bool = True) -> bool:
    existing = {lab["name"].lower(): lab for lab in gh.paginate(f"/repos/{repo}/labels")}
    ok = True
    for name, color, description in LABELS:
        want = {"color": color, "description": description}
        have = existing.get(name.lower())
        if have is None:
            state = "created"
            if apply:
                gh.post(f"/repos/{repo}/labels", {"name": name, **want})
        elif have["name"] == name and {k: have.get(k) for k in want} == want:
            state = "unchanged"
        else:
            state = "updated"
            if apply:
                gh.patch(label_path(repo, have["name"]), {"new_name": name, **want})
        ok &= report(f"label {name}", state, apply)
    return ok


def file_content(template: str) -> str:
    """A template's text; .agentconfig gets agt.version = the installed X.Y."""
    text = files("agt").joinpath("templates", template).read_text()
    if template == "agentconfig":
        pin = ".".join(version_check.installed().split(".")[:2])
        text = PIN_LINE.sub(rf"\g<1>{pin}", text, count=1)
    return text


def read_file(gh: github.GitHub, repo: str, branch: str, path: str) -> dict | None:
    """The contents API entry for `path` on `branch` (with "sha", "content"), or None."""
    try:
        return gh.get(f"/repos/{repo}/contents/{quote(path)}?ref={quote(branch)}")
    except github.GitHubError as e:
        if e.status != 404:
            raise
        return None


def decoded(entry: dict) -> str:
    return base64.b64decode(entry["content"]).decode()


def ensure_file(
    gh: github.GitHub,
    repo: str,
    branch: str,
    path: str,
    content: str,
    overwrite: bool,
    *,
    apply: bool = True,
) -> bool:
    have = read_file(gh, repo, branch, path)
    body = {"content": base64.b64encode(content.encode()).decode(), "branch": branch}
    url = f"/repos/{repo}/contents/{quote(path)}"
    if have is None:
        state = "created"
        if apply:
            gh.put(url, {"message": f"agt setup: add {path}", **body})
    elif decoded(have) == content:
        state = "unchanged"
    elif not overwrite:
        state = "kept"
    else:
        state = "updated"
        if apply:
            gh.put(url, {"message": f"agt setup: update {path}", **body, "sha": have["sha"]})
    return report(f"file {path}", state, apply)


def run(gh: github.GitHub, repo: str, *, apply: bool = True) -> bool:
    """Every step; with apply=False only report. True if nothing needed changing."""
    branch = gh.get(f"/repos/{repo}")["default_branch"]  # fails clearly if not visible
    print(f"{'Setting up' if apply else 'Checking'} {repo} (default branch {branch})")
    ok = ensure_labels(gh, repo, apply=apply)
    for path, template, overwrite in FILES:
        ok &= ensure_file(gh, repo, branch, path, file_content(template), overwrite, apply=apply)
    ok &= rulesets.ensure_rulesets(gh, repo, apply=apply)
    return ok


def main(argv: list[str], prog: str = "agt setup") -> int:
    parser = argparse.ArgumentParser(prog=prog, description=__doc__.splitlines()[0])
    parser.add_argument("repo", help="the project repo, as owner/name")
    args = parser.parse_args(argv)
    if not REPO_ARG.fullmatch(args.repo):
        parser.error(f"repo must be owner/name, not {args.repo!r}")
    run(github.GitHub(github.token()), args.repo)
    return 0
