"""agt.session: how agt starts headless agent sessions (environment and command)."""

import json
import subprocess
from pathlib import Path

import pytest

from agt import session
from agt.errors import AgtError


@pytest.fixture
def gh_dir(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "gh").write_text('#!/bin/sh\necho real-gh "$@" token=$GH_TOKEN\n')
    (bin_dir / "gh").chmod(0o755)
    return bin_dir


def test_environment_leaves_github_only_to_agt_as(tmp_path, gh_dir):
    state = tmp_path / "state"
    base = {
        "PATH": f"{gh_dir}:/bin",
        "HOME": "/home/me",
        "GH_TOKEN": "owner",
        "GITHUB_TOKEN": "owner",
        "GH_ENTERPRISE_TOKEN": "x",
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "core.editor",
        "GIT_CONFIG_VALUE_0": "vi",
        "GIT_AUTHOR_NAME": "agt-lead[bot]",
        "GIT_COMMITTER_EMAIL": "1+agt-lead[bot]@users.noreply.github.com",
    }
    env = session.environment(base, role="lead", root=Path("/w/proj"), state=state)
    assert env["PATH"] == f"{state / 'bin-lead'}:{gh_dir}:/bin" and env["HOME"] == "/home/me"
    assert not {"GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN"} & env.keys()
    assert env["GH_CONFIG_DIR"] == str(state / "gh-none")
    assert (state / "gh-none").is_dir()
    assert env["AGT_GUARD_ROOT"] == "/w/proj"
    # the owner's git credentials for github.com are cleared; core.editor is kept
    assert env["GIT_CONFIG_COUNT"] == "2"
    assert env["GIT_CONFIG_KEY_0"] == "core.editor"
    assert env["GIT_CONFIG_KEY_1"] == "credential.https://github.com.helper"
    assert env["GIT_CONFIG_VALUE_1"] == ""
    assert not [k for k in env if k.startswith(("GIT_AUTHOR", "GIT_COMMITTER"))]
    assert base["GH_TOKEN"] == "owner"  # not modified in place


def test_environment_sets_the_bot_as_author(tmp_path, gh_dir):
    author = ("agt-engineer[bot]", "2+agt-engineer[bot]@users.noreply.github.com")
    base = {"PATH": str(gh_dir), "GIT_AUTHOR_NAME": "agt-lead[bot]"}
    env = session.environment(base, role="engineer", root=tmp_path, state=tmp_path, author=author)
    for who in ("AUTHOR", "COMMITTER"):
        assert (env[f"GIT_{who}_NAME"], env[f"GIT_{who}_EMAIL"]) == author


def test_claude_command_runs_a_skill_headless_with_the_guard():
    cmd = session.claude_command("/lead do things", name="agt lead")
    assert cmd[:3] == ["claude", "-p", "/lead do things"]
    assert cmd[cmd.index("--permission-mode") + 1] == "auto"
    assert cmd[cmd.index("--output-format") + 1] == "json"
    assert cmd[cmd.index("--name") + 1] == "agt lead"
    settings = json.loads(cmd[cmd.index("--settings") + 1])
    assert settings["hooks"]["PreToolUse"][0]["hooks"][0]["command"] == "agt guard"


def test_gh_stand_in_runs_gh_through_agt_as(tmp_path, gh_dir):
    agt = tmp_path / "agtbin"
    agt.mkdir()
    (agt / "agt").write_text('#!/bin/sh\necho agt "$@"\n')
    (agt / "agt").chmod(0o755)
    base = {"PATH": f"{gh_dir}:{agt}:/bin:/usr/bin"}
    env = session.environment(base, role="engineer", root=tmp_path, state=tmp_path / "s")
    out = subprocess.run(["gh", "issue", "view", "7"], env=env, capture_output=True, text=True)
    assert out.stdout == f"agt as engineer -- {gh_dir / 'gh'} issue view 7\n"
    env["GH_TOKEN"] = "bot"  # inside `agt as`: straight to the real gh
    out = subprocess.run(["gh", "pr", "list"], env=env, capture_output=True, text=True)
    assert out.stdout == "real-gh pr list token=bot\n"


def test_environment_needs_gh(tmp_path):
    with pytest.raises(AgtError, match="gh not found"):
        session.environment({"PATH": str(tmp_path)}, role="lead", root=tmp_path, state=tmp_path)


def test_codex_command_runs_in_the_workspace_sandbox_with_network(tmp_path):
    cmd = session.codex_command("$review-pr 12", cwd=tmp_path, last=tmp_path / "x.last")
    assert cmd[cmd.index("--output-last-message") + 1] == str(tmp_path / "x.last")
    assert cmd[:2] == ["codex", "exec"]
    assert cmd[cmd.index("--sandbox") + 1] == "workspace-write"
    assert "sandbox_workspace_write.network_access=true" in cmd
    assert cmd[cmd.index("--cd") + 1] == str(tmp_path)
    assert cmd[-1] == "$review-pr 12"
