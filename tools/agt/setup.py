"""setup: configure a project repo for the team, idempotently (SPEC 9).

    agt setup <owner/repo>
    agt setup --files

Each step reports created / updated / unchanged; running it again changes nothing.
Steps: labels; files committed to the default branch: the issue forms (kept in step with
agt's templates), .agentconfig (pinned to this agt; never overwritten) and the workflow stubs
(calling agent-team's reusable workflows at the project's pin); then the rulesets
(agt.rulesets). Rulesets come last: once they're on, the branch takes no direct commits, so
a later file update is reported as blocked (exit 1) and goes through a PR instead:
`agt setup --files` writes the same files into the current checkout, to commit on a branch.
"""

from __future__ import annotations

import argparse
import base64
import re
import tempfile
from importlib.resources import files
from pathlib import Path
from urllib.parse import quote

from agt import config, github, gitutil, rulesets, version_check
from agt.errors import AgtError
from agt.steps import report

# (name, color, description); GitHub returns colors in lowercase.
# in-progress:<engineer> is created by `agt claim`.
LABELS = [
    ("needs-triage", "fbca04", "Filed by hand; not yet through draft-issue"),
    ("needs-info", "d93f0b", "Blocked on open questions"),
    ("ready", "0e8a16", "Passes issue-lint; can be built"),
    ("agent-filed", "c5def5", "Filed by an agent"),
    ("needs-owner", "b60205", "Waiting for the owner's decision"),
    ("needs-owner-merge", "d4c5f9", "Only the merge waits for the owner's decision"),
]
# (path in the project, template under agt/templates, overwrite if different)
FILES = [
    (".github/ISSUE_TEMPLATE/bug.yml", "ISSUE_TEMPLATE/bug.yml", True),
    (".github/ISSUE_TEMPLATE/feature.yml", "ISSUE_TEMPLATE/feature.yml", True),
    (".github/ISSUE_TEMPLATE/config.yml", "ISSUE_TEMPLATE/config.yml", True),
    (".agentconfig", "agentconfig", False),  # the project's own settings once written
    (".github/workflows/agt-issue-lint.yml", "workflows/issue-lint.yml", True),
    (".github/workflows/agt-pr-checks.yml", "workflows/pr-checks.yml", True),
]
# owner/name of agent-team, whose reusable workflows the stubs call.
AGT_REPO = version_check.REPO_URL.removeprefix("https://github.com/")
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


def installed_pin() -> str:
    """X.Y of the installed agt: the pin a new project gets."""
    return ".".join(version_check.installed().split(".")[:2])


def file_content(template: str, pin: str | None = None) -> str:
    """A template's text. .agentconfig gets agt.version = the installed X.Y; workflow stubs
    call agent-team at `pin` (default: the installed X.Y)."""
    text = files("agt").joinpath("templates", template).read_text()
    if template == "agentconfig":
        text = PIN_LINE.sub(rf"\g<1>{installed_pin()}", text, count=1)
    if template.startswith("workflows/"):
        text = text.replace("{agt_repo}", AGT_REPO).replace("{pin}", pin or installed_pin())
    return text


def agentconfig_values(entry: dict, key: str) -> list[str]:
    """All values of `key` in a contents-API .agentconfig entry (empty if unset)."""
    with tempfile.TemporaryDirectory() as tmp:
        file = Path(tmp) / ".agentconfig"
        file.write_text(decoded(entry))
        values = config.read(file, key, all_values=True)
    return [v.strip() for v in values or []]


def agentconfig_pin(entry: dict) -> str | None:
    """agt.version in a contents-API .agentconfig entry, or None if it pins none."""
    values = agentconfig_values(entry, "agt.version")
    return values[-1] if values else None


def project_pin(entry: dict | None) -> str | None:
    """agt.version from the project's .agentconfig entry (the installed X.Y if there is no
    .agentconfig yet); None if it pins no valid version."""
    if entry is None:
        return installed_pin()
    pin = agentconfig_pin(entry)
    return pin if pin is not None and version_check.PIN.fullmatch(pin) else None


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
            try:
                gh.put(url, {"message": f"agt setup: update {path}", **body, "sha": have["sha"]})
            except github.GitHubError as e:
                if e.status != 409 or "rule violation" not in str(e).lower():
                    raise
                state = "blocked"
    return report(f"file {path}", state, apply)


def write_files(root: Path) -> bool:
    """`agt setup --files`: write the project files into the checkout at `root`."""
    local = root / ".agentconfig"
    values = config.read(local, "agt.version") if local.is_file() else None
    pin = values[-1].strip() if values else installed_pin()
    for path, template, overwrite in FILES:
        target, text = root / path, file_content(template, pin)
        if not target.exists():
            state = "created"
        elif target.read_text() == text:
            state = "unchanged"
        elif not overwrite:
            state = "kept"
        else:
            state = "updated"
        if state in ("created", "updated"):
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text)
        report(f"file {path}", state, True)
    return True


def run(gh: github.GitHub, repo: str, *, apply: bool = True) -> bool:
    """Every step; with apply=False only report. True if nothing needed changing."""
    branch = gh.get(f"/repos/{repo}")["default_branch"]  # fails clearly if not visible
    print(f"{'Setting up' if apply else 'Checking'} {repo} (default branch {branch})")
    ok = ensure_labels(gh, repo, apply=apply)
    agentconfig = read_file(gh, repo, branch, ".agentconfig")
    pin = project_pin(agentconfig)
    if pin is None:
        if apply:
            raise AgtError(f"{repo}'s .agentconfig has no valid agt.version (X.Y); fix it first")
        print("workflow stubs: unknown (no valid agt.version to pin them to)")
        ok = False
    for path, template, overwrite in FILES:
        if pin is None and template.startswith("workflows/"):
            continue
        text = file_content(template, pin)
        ok &= ensure_file(gh, repo, branch, path, text, overwrite, apply=apply)
    checks = agentconfig_values(agentconfig, "review.requiredCheck") if agentconfig else []
    ok &= rulesets.ensure_rulesets(gh, repo, project_checks=checks, apply=apply)
    return ok


def main(argv: list[str], prog: str = "agt setup") -> int:
    parser = argparse.ArgumentParser(prog=prog, description=__doc__.splitlines()[0])
    parser.add_argument("repo", nargs="?", help="the project repo, as owner/name")
    parser.add_argument(
        "--files", action="store_true", help="write the project files into this checkout"
    )
    args = parser.parse_args(argv)
    if args.files:
        if args.repo:
            parser.error("--files writes into the current checkout; give no repo")
        write_files(gitutil.toplevel())
        return 0
    if args.repo is None or not REPO_ARG.fullmatch(args.repo):
        parser.error(f"repo must be owner/name, not {args.repo!r}")
    return 0 if run(github.GitHub(github.token()), args.repo) else 1
