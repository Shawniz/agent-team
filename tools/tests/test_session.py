"""agt.session: how agt starts headless agent sessions (environment and command)."""

import json
from pathlib import Path

from agt import session


def test_environment_leaves_github_only_to_agt_as(tmp_path):
    base = {
        "PATH": "/bin",
        "HOME": "/home/me",
        "GH_TOKEN": "owner",
        "GITHUB_TOKEN": "owner",
        "GH_ENTERPRISE_TOKEN": "x",
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "core.editor",
        "GIT_CONFIG_VALUE_0": "vi",
    }
    env = session.environment(base, root=Path("/w/proj"), state=tmp_path)
    assert env["PATH"] == "/bin" and env["HOME"] == "/home/me"
    assert not {"GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN"} & env.keys()
    assert env["GH_CONFIG_DIR"] == str(tmp_path / "gh-none")
    assert (tmp_path / "gh-none").is_dir()
    assert env["AGT_GUARD_ROOT"] == "/w/proj"
    # the owner's git credentials for github.com are cleared; core.editor is kept
    assert env["GIT_CONFIG_COUNT"] == "2"
    assert env["GIT_CONFIG_KEY_0"] == "core.editor"
    assert env["GIT_CONFIG_KEY_1"] == "credential.https://github.com.helper"
    assert env["GIT_CONFIG_VALUE_1"] == ""
    assert base["GH_TOKEN"] == "owner"  # not modified in place


def test_claude_command_runs_a_skill_headless_with_the_guard():
    cmd = session.claude_command("/lead do things", name="agt lead")
    assert cmd[:3] == ["claude", "-p", "/lead do things"]
    assert cmd[cmd.index("--permission-mode") + 1] == "auto"
    assert cmd[cmd.index("--output-format") + 1] == "json"
    assert cmd[cmd.index("--name") + 1] == "agt lead"
    settings = json.loads(cmd[cmd.index("--settings") + 1])
    assert settings["hooks"]["PreToolUse"][0]["hooks"][0]["command"] == "agt guard"
