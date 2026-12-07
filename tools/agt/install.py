"""install: link team/skills/* into the user's Claude and Codex skill folders.

    agt install [--source <agent-team checkout>]

Skills are linked, not copied, so updating the checkout updates them. An existing folder
of the same name is never overwritten. Also says how to source wt.sh (wt, wt-resume).
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

from agt import gitutil
from agt.errors import AgtError

# Claude Code: ~/.claude/skills. Codex: ~/.agents/skills (documented; 0.172 also reads
# ~/.codex/skills). Both verified in docs/decisions.md.
SKILL_FOLDERS = (".claude/skills", ".agents/skills")
FRONT_KEY = re.compile(r"^(\w+):\s*(.*)$")


def find_source(given: str | None) -> Path:
    if given:
        root = Path(given).resolve()
    elif gitutil.is_git_repo():
        root = gitutil.toplevel()
    else:
        root = Path.cwd()
    if not (root / "team" / "skills").is_dir():
        raise AgtError(
            "no team/skills here; run agt install in the agent-team checkout "
            "or pass --source <path>"
        )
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
            elif target.exists() or target.is_symlink():
                print(f"CONFLICT: {target} exists and is not a link to {skill}")
                conflicts += 1
            else:
                target.symlink_to(skill, target_is_directory=True)
                print(f"linked: {target} -> {skill}")
    return conflicts


def wt_sh_advice(root: Path) -> None:
    line = f'. "{root / "tools" / "shell" / "wt.sh"}"'
    zshrc = Path.home() / ".zshrc"
    if zshrc.is_file() and line in zshrc.read_text().splitlines():
        print("wt.sh: already sourced in ~/.zshrc")
    else:
        print(f"To use wt and wt-resume, add this line to ~/.zshrc:\n  {line}")


def main(argv: list[str], prog: str = "agt install") -> int:
    parser = argparse.ArgumentParser(prog=prog, description=__doc__.splitlines()[0])
    parser.add_argument("--source", help="the agent-team checkout (default: the current repo)")
    args = parser.parse_args(argv)

    root = find_source(args.source)
    conflicts = link_skills(find_skills(root))
    wt_sh_advice(root)
    if conflicts:
        raise AgtError(
            f"{conflicts} skill folder(s) in the way; move them and run agt install again"
        )
    return 0
