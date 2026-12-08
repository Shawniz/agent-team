"""agt install: link team/skills/* into the Claude and Codex skill folders (HOME is a temp dir)."""

from pathlib import Path

import pytest

from agt import install

REPO = Path(__file__).resolve().parents[2]


def skill(root: Path, name: str, front: str | None = None) -> Path:
    d = root / "team" / "skills" / name
    d.mkdir(parents=True)
    front = front if front is not None else f"name: {name}\ndescription: Does {name}."
    (d / "SKILL.md").write_text(f"---\n{front}\n---\n\n# {name}\n")
    return d


@pytest.fixture
def source(tmp_path) -> Path:
    root = tmp_path / "agent-team"
    skill(root, "alpha")
    skill(root, "beta", 'name: "beta"\ndescription: "Use when: anything."')
    (root / "tools" / "shell").mkdir(parents=True)
    (root / "tools" / "shell" / "wt.sh").write_text("# wt\n")
    return root


def folders() -> list[Path]:
    return [Path.home() / ".claude" / "skills", Path.home() / ".agents" / "skills"]


def test_links_every_skill_into_both_folders(run_tool, source):
    r = run_tool("agt", "install", "--source", str(source))
    assert r.returncode == 0, r.stderr
    for folder in folders():
        for name in ("alpha", "beta"):
            link = folder / name
            assert link.is_symlink()
            assert link.resolve() == (source / "team" / "skills" / name).resolve()
            assert f"linked: {link} -> {source / 'team' / 'skills' / name}" in r.stdout


def test_second_run_changes_nothing(run_tool, source):
    run_tool("agt", "install", "--source", str(source))
    r = run_tool("agt", "install", "--source", str(source))
    assert r.returncode == 0
    assert r.stdout.count("already linked: ") == 4
    assert "linked: " not in r.stdout.replace("already linked: ", "")


def test_existing_skill_is_never_overwritten(run_tool, source):
    mine = folders()[0] / "alpha"
    mine.mkdir(parents=True)
    (mine / "SKILL.md").write_text("my own alpha")
    r = run_tool("agt", "install", "--source", str(source))
    assert r.returncode == 1
    assert (
        f"CONFLICT: {mine} exists and is not a link to {source / 'team/skills/alpha'}" in r.stdout
    )
    assert (mine / "SKILL.md").read_text() == "my own alpha"
    assert (folders()[0] / "beta").is_symlink()  # the rest still installed
    assert r.stderr == "error: 1 skill folder(s) in the way; move them and run agt install again\n"


@pytest.mark.parametrize(
    ("front", "problem"),
    [
        ("name: gamma", "no description"),
        ("name: other\ndescription: x", "name 'other' does not match its folder 'gamma'"),
        ("name: gamma\ndescription: Use when: always", "unquoted value contains ': '"),
    ],
)
def test_invalid_skill_stops_before_linking(run_tool, source, front, problem):
    skill(source, "gamma", front)
    r = run_tool("agt", "install", "--source", str(source))
    assert r.returncode == 1
    assert r.stderr == f"error: {source / 'team/skills/gamma/SKILL.md'}: {problem}\n"
    assert not any(f.exists() for f in folders())


def test_prints_how_to_source_wt_sh_until_it_is_sourced(run_tool, source):
    line = f'. "{source / "tools/shell/wt.sh"}"'
    r = run_tool("agt", "install", "--source", str(source))
    assert f"To use wt and wt-resume, add this line to ~/.zshrc:\n  {line}\n" in r.stdout
    (Path.home() / ".zshrc").write_text(f"export X=1\n{line}\n")
    r = run_tool("agt", "install", "--source", str(source))
    assert "wt.sh: already sourced in ~/.zshrc\n" in r.stdout


def test_source_defaults_to_the_checkout_it_runs_in(run_tool, repo):
    skill(repo.main, "alpha")
    r = run_tool("agt", "install")
    assert r.returncode == 0, r.stderr
    assert (folders()[1] / "alpha").resolve() == (repo.main / "team/skills/alpha").resolve()


def test_outside_the_checkout_needs_source(run_tool, repo):
    r = run_tool("agt", "install")
    assert (r.returncode, r.stderr) == (
        1,
        "error: no team/skills here; run agt install in the agent-team checkout "
        "or pass --source <path>\n",
    )


def test_this_repos_skills_are_valid():
    names = [s.name for s in install.find_skills(REPO)]
    assert {"draft-issue", "work-issue", "review-pr", "lead"} <= set(names)
