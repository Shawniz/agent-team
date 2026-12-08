"""team/ stays consistent: skills name real decision owners and real agt commands (SPEC 6)."""

import re
from pathlib import Path

import pytest

from agt.cli import COMMANDS

TEAM = Path(__file__).resolve().parents[2] / "team"
DOCS = sorted(TEAM.rglob("*.md"))

# Phrases from before the roles existed. Each names no decision owner, or an old tool.
FORBIDDEN = [
    r"\b(ask|tell|wait for|until) (a|the) human\b",
    r"\ba human (says|asked|answers|approves)\b",
    r"\bagent-tools\b",
    r"\bapproval gate\b",
    r"\bgh pr checks\b[^\n]*--watch(?![^\n]*--interval)",
]

# SPEC 5.2 commands the skills already call; phases 6-7 build them (docs/decisions.md).
PLANNED = {"claim", "release", "launch", "pause", "resume", "watch", "escalate", "handoff"}


def text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_team_docs_exist():
    names = {p.relative_to(TEAM).as_posix() for p in DOCS}
    assert {"handbook.md", "roles/lead.md", "skills/lead/SKILL.md"} <= names


@pytest.mark.parametrize("pattern", FORBIDDEN)
def test_no_forbidden_phrase(pattern):
    hits = [
        f"{p.relative_to(TEAM)}:{n}: {line.strip()}"
        for p in DOCS
        for n, line in enumerate(text(p).splitlines(), 1)
        if re.search(pattern, line, re.IGNORECASE)
    ]
    assert hits == []


def test_agt_commands_are_real_or_planned():
    used = {m for p in DOCS for m in re.findall(r"\bagt ([a-z][a-z-]*)", text(p))}
    assert used, "the skills should call agt commands"
    assert used - set(COMMANDS) - PLANNED == set()


def test_planned_commands_are_not_built_yet():
    # Once one is built, drop it from PLANNED so this test keeps its meaning.
    assert PLANNED & set(COMMANDS) == set()


def test_role_files_referenced_exist():
    refs = {m for p in DOCS for m in re.findall(r"\broles/([a-z]+)\.md\b", text(p))}
    assert refs
    assert {r for r in refs if not (TEAM / "roles" / f"{r}.md").is_file()} == set()


def test_forbidden_phrases_are_caught():
    # The patterns themselves: each matches the kind of line it exists to stop.
    samples = [
        "If it fails, stop and ask the human.",
        "Close only if a human says so.",
        "install agent-tools first",
        "There is exactly ONE approval gate.",
        "Wait for CI: `gh pr checks MY_BRANCH --watch`.",
    ]
    for pattern, sample in zip(FORBIDDEN, samples, strict=True):
        assert re.search(pattern, sample, re.IGNORECASE), pattern
    assert not re.search(FORBIDDEN[4], "`gh pr checks X --watch --interval 300`")
