"""agt as <role> -- <cmd>: run a command as a role's bot."""

from __future__ import annotations

import subprocess

import pytest

from agt import apps, as_role, cli
from agt.errors import AgtError

IDENT = apps.Identity(
    token="ghs_minted",
    login="x-agt-engineer[bot]",
    email="4242+x-agt-engineer[bot]@users.noreply.github.com",
    expires_at="2026-12-07T13:00:00Z",
)


def test_environment_sets_token_author_and_committer():
    env = as_role.environment(IDENT, {"PATH": "/bin", "GITHUB_TOKEN": "owner-token"})
    assert env["PATH"] == "/bin"
    assert env["GH_TOKEN"] == env["GITHUB_TOKEN"] == "ghs_minted"  # the owner's is replaced
    for who in ("AUTHOR", "COMMITTER"):
        assert env[f"GIT_{who}_NAME"] == "x-agt-engineer[bot]"
        assert env[f"GIT_{who}_EMAIL"] == IDENT.email


def test_environment_appends_to_existing_git_config_entries():
    env = as_role.environment(
        IDENT, {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "a.b", "GIT_CONFIG_VALUE_0": "c"}
    )
    assert env["GIT_CONFIG_KEY_0"] == "a.b"
    assert env["GIT_CONFIG_COUNT"] == "3"
    assert env["GIT_CONFIG_KEY_1"] == env["GIT_CONFIG_KEY_2"] == as_role.HELPER_KEY
    assert env["GIT_CONFIG_VALUE_1"] == ""  # clears the user's helpers for github.com


def test_git_uses_the_token_and_commits_as_the_bot(tmp_path):
    """The environment, applied to real git: credentials and authorship."""
    env = as_role.environment(IDENT, {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path)})
    env["GIT_CONFIG_GLOBAL"] = str(tmp_path / "gitconfig")
    (tmp_path / "gitconfig").write_text(
        "[credential]\n\thelper = !echo password=owner-secret #\n"  # must not be used
    )

    def git(*args: str, stdin: str | None = None) -> str:
        r = subprocess.run(
            ["git", *args], cwd=tmp_path, env=env, input=stdin, capture_output=True, text=True
        )
        assert r.returncode == 0, r.stderr
        return r.stdout

    filled = git("credential", "fill", stdin="protocol=https\nhost=github.com\n\n")
    assert "username=x-access-token\npassword=ghs_minted\n" in filled
    git("init", "-q")
    git("commit", "-q", "--allow-empty", "-m", "x")
    assert git("log", "-1", "--format=%an <%ae>|%cn <%ce>").strip() == (
        f"{IDENT.login} <{IDENT.email}>|{IDENT.login} <{IDENT.email}>"
    )


@pytest.fixture
def ran(monkeypatch):
    """Capture what `agt as` would exec, and the identity it asked for."""
    calls: dict = {}

    def identity(role: str, repo: str) -> apps.Identity:
        calls["identity"] = (role, repo)
        return IDENT

    def execvpe(file: str, args: list[str], env: dict) -> None:
        calls["exec"] = (file, args, env)

    monkeypatch.setattr(apps, "identity", identity)
    monkeypatch.setattr(as_role.os, "execvpe", execvpe)
    return calls


def test_main_execs_the_command_as_the_role(ran, capsys):
    as_role.main(["engineer", "--repo", "o/r", "--", "gh", "pr", "create"])
    assert ran["identity"] == ("engineer", "o/r")
    file, args, env = ran["exec"]
    assert (file, args) == ("gh", ["gh", "pr", "create"])
    assert env["GH_TOKEN"] == "ghs_minted"
    err = capsys.readouterr().err
    assert "x-agt-engineer[bot]" in err and "o/r" in err and "ghs_minted" not in err


def test_repo_defaults_to_the_origin_remote(ran, repo, monkeypatch):
    repo.git("remote", "set-url", "origin", "git@github.com:own/proj.git")
    monkeypatch.chdir(repo.main)
    as_role.main(["reviewer", "--", "true"])
    assert ran["identity"] == ("reviewer", "own/proj")


@pytest.mark.parametrize(
    "argv", [["engineer"], ["engineer", "--"], ["engineer", "true"], ["--", "true"]]
)
def test_role_and_command_are_required(argv, ran, capsys):
    with pytest.raises(SystemExit) as e:
        as_role.main(argv)
    assert e.value.code == 2
    assert "exec" not in ran


def test_bad_repo_is_a_usage_error(ran):
    with pytest.raises(SystemExit):
        as_role.main(["engineer", "--repo", "nope", "--", "true"])


def test_missing_command_is_an_error(monkeypatch):
    monkeypatch.setattr(apps, "identity", lambda role, repo: IDENT)
    with pytest.raises(AgtError, match="command not found: no-such-cmd-xyz"):
        as_role.main(["engineer", "--repo", "o/r", "--", "no-such-cmd-xyz"])


def test_registered_in_the_cli():
    assert cli.COMMANDS["as"][0] == "agt.as_role"
