"""install: link team/skills/* into the user's Claude and Codex skill folders.

    agt install [--source <agent-team checkout>]

By default the skills come from the release of the installed agt: a checkout of agent-team
kept at `$XDG_DATA_HOME/agt/agent-team` (default ~/.local/share), detached at the tag
`v<installed version>`. Run it after each `uv tool install`, so skills and agt match;
`agt doctor` reports when they don't. `--source` links a working checkout instead (for
developing the skills). A link to another checkout's skill is moved; a folder of the same
name is never overwritten. Also says how to source wt.sh (wt, wt-resume).
"""

from __future__ import annotations

import argparse
import os
import re
from pathlib import Path

from agt import gitutil, version_check
from agt.errors import AgtError

# Claude Code: ~/.claude/skills. Codex: ~/.agents/skills (documented; 0.172 also reads
# ~/.codex/skills). Both verified in docs/decisions.md.
SKILL_FOLDERS = (".claude/skills", ".agents/skills")
FRONT_KEY = re.compile(r"^(\w+):\s*(.*)$")
RELEASE_URL = version_check.REPO_URL


def release_dir() -> Path:
    base = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    return Path(base) / "agt" / "agent-team"


def release_checkout() -> Path:
    """The release checkout, cloned if missing and moved to the installed version's tag."""
    root, tag = release_dir(), f"v{version_check.installed()}"
    if not (root / ".git").exists():
        root.parent.mkdir(parents=True, exist_ok=True)
        gitutil.git("clone", "-q", RELEASE_URL, str(root))
    gitutil.git("-C", str(root), "fetch", "-q", "--force", "--tags", "origin")
    if gitutil.run_git(
        "-C", str(root), "rev-parse", "-q", "--verify", f"{tag}^{{commit}}"
    ).returncode:
        raise AgtError(f"agent-team has no release tag {tag} for the installed agt")
    gitutil.git("-C", str(root), "checkout", "-q", "--detach", tag)
    print(f"skills: {root} at {tag}")
    return root


def find_source(given: str) -> Path:
    root = Path(given).resolve()
    if not (root / "team" / "skills").is_dir():
        raise AgtError(f"no team/skills in {root}")
    return root


def frontmatter(skill_md: Path) -> dict[str, str]:
    """The `key: value` lines between the opening `---` lines, quotes removed."""
    lines = skill_md.read_text().splitlines()
    if not lines or lines[0].strip() != "---" or "---" not in (x.strip() for x in lines[1:]):
        raise AgtError(f"{skill_md}: no frontmatter (--- ... ---)")
    fields: dict[str, str] = {}
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if m := FRONT_KEY.match(line):
            key, value = m.groups()
            if value[:1] in "\"'" and value[-1:] == value[:1] and len(value) > 1:
                value = value[1:-1]
            elif ": " in value:
                raise AgtError(f"{skill_md}: unquoted value contains ': '")
            fields[key] = value.strip()
    return fields


def find_skills(root: Path) -> list[Path]:
    """The skill folders under team/skills, each checked for name + description."""
    skills = sorted(d for d in (root / "team" / "skills").iterdir() if (d / "SKILL.md").is_file())
    for d in skills:
        meta = frontmatter(d / "SKILL.md")
        if meta.get("name") != d.name:
            raise AgtError(
                f"{d / 'SKILL.md'}: name '{meta.get('name', '')}' does not match its folder "
                f"'{d.name}'"
            )
        if not meta.get("description"):
            raise AgtError(f"{d / 'SKILL.md'}: no description")
    return skills


def link_skills(skills: list[Path]) -> int:
    """Link each skill into each folder; return how many targets were in the way."""
    conflicts = 0
    for folder in (Path.home() / f for f in SKILL_FOLDERS):
        folder.mkdir(parents=True, exist_ok=True)
        for skill in skills:
            target = folder / skill.name
            if target.is_symlink() and target.resolve() == skill.resolve():
                print(f"already linked: {target}")
            elif target.is_symlink() and Path(os.readlink(target)).parts[-3:-1] == (
                "team",
                "skills",
            ):
                target.unlink()
                target.symlink_to(skill, target_is_directory=True)
                print(f"relinked: {target} -> {skill}")
            elif target.exists() or target.is_symlink():
                print(f"CONFLICT: {target} exists and is not a link to {skill}")
                conflicts += 1
            else:
                target.symlink_to(skill, target_is_directory=True)
                print(f"linked: {target} -> {skill}")
    return conflicts


def skills_ok() -> bool:
    """Whether every skill folder links the release of the installed agt (agt doctor)."""
    root, tag = release_dir(), f"v{version_check.installed()}"
    if not (root / ".git").exists():
        print("skills: no release checkout; run agt install")
        return False
    at = gitutil.run_git("-C", str(root), "tag", "--points-at", "HEAD").stdout.split()
    if tag not in at:
        print(f"skills: the release checkout is not at {tag}; run agt install")
        return False
    for folder in (Path.home() / f for f in SKILL_FOLDERS):
        for skill in find_skills(root):
            target = folder / skill.name
            if not (target.is_symlink() and target.resolve() == skill.resolve()):
                print(f"skills: {target} is not linked to the release; run agt install")
                return False
    print(f"skills: ok ({tag})")
    return True


def wt_sh_advice(root: Path) -> None:
    line = f'. "{root / "tools" / "shell" / "wt.sh"}"'
    zshrc = Path.home() / ".zshrc"
    if zshrc.is_file() and line in zshrc.read_text().splitlines():
        print("wt.sh: already sourced in ~/.zshrc")
    else:
        print(f"To use wt and wt-resume, add this line to ~/.zshrc:\n  {line}")


def main(argv: list[str], prog: str = "agt install") -> int:
    parser = argparse.ArgumentParser(prog=prog, description=__doc__.splitlines()[0])
    parser.add_argument(
        "--source", help="link a working agent-team checkout (default: the installed release)"
    )
    args = parser.parse_args(argv)

    root = find_source(args.source) if args.source else release_checkout()
    conflicts = link_skills(find_skills(root))
    wt_sh_advice(root)
    if conflicts:
        raise AgtError(
            f"{conflicts} skill folder(s) in the way; move them and run agt install again"
        )
    return 0
