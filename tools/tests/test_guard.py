"""agt guard: a PreToolUse hook refusing recursive deletes outside the session's folder."""

import io
import json

import pytest

from agt import guard

ROOT = "/work/proj-wt"


def blocked(command, cwd=ROOT):
    return guard.problem(command, cwd=cwd, root=ROOT)


@pytest.mark.parametrize(
    "command",
    [
        "rm -rf build",
        "rm -r build/ dist/",
        "rm -rf ./node_modules/*",
        "rm -rf *.egg-info",
        "rm -rf /work/proj-wt/build",
        "rm -f a.txt b.txt",  # not recursive
        "rm notes.md",
        "find . -name '*.pyc' -delete",
        "find build -type f -exec rm {} +",
        "git clean -fdx",
        "ls -la && rm -rf .pytest_cache",
        "echo 'rm -rf /' > notes.txt",  # quoted text, not a command
        "uv run pytest -q",
    ],
)
def test_allowed(command):
    assert blocked(command) is None


@pytest.mark.parametrize(
    ("command", "why"),
    [
        ("rm -rf /", "outside"),
        ("rm -rf ~", "outside"),
        ("rm -rf ~/Desktop", "outside"),
        ("rm -rf ../other-project", "outside"),
        ("rm -fr /tmp/x", "outside"),
        ("rm -R -f /work", "outside"),
        ("rm --recursive /etc", "outside"),
        ("rm -rf .", "the session's whole folder"),
        ("rm -rf /work/proj-wt", "the session's whole folder"),
        ("rm -rf $HOME/x", "can't tell"),
        ('rm -rf "$DIR"', "can't tell"),
        ("rm -rf $(pwd)/..", "can't tell"),
        ("rm -rf `pwd`", "can't tell"),
        ("cd .. && rm -rf proj", "after a cd"),
        ("pushd /tmp; rm -rf x", "after a cd"),
        ("find / -name x -delete", "outside"),
        ("find .. -exec rm -rf {} +", "outside"),
        ("ls | xargs rm -rf", "can't tell"),
        ("sudo rm -rf /var", "outside"),
        ("bash -c 'rm -rf /'", "outside"),
        ('sh -c "cd / && rm -rf usr"', "after a cd"),
        ("git -C /work/other clean -fdx", "outside"),
        ("rm -rf", "can't tell"),
        ("rm -rf 'unterminated", "can't parse"),
    ],
)
def test_blocked(command, why):
    reason = blocked(command)
    assert reason is not None and why in reason, reason


def test_a_session_started_in_a_subfolder_may_delete_within_its_root():
    assert blocked("rm -rf ../build", cwd=f"{ROOT}/src") is None
    assert "outside" in blocked("rm -rf ../../x", cwd=f"{ROOT}/src")


def hook(monkeypatch, payload, env_root=ROOT):
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(payload)))
    if env_root:
        monkeypatch.setenv("AGT_GUARD_ROOT", env_root)
    else:
        monkeypatch.delenv("AGT_GUARD_ROOT", raising=False)
    return guard.main([])


def test_hook_blocks_with_exit_2_and_tells_claude_why(monkeypatch, capsys):
    payload = {"tool_name": "Bash", "tool_input": {"command": "rm -rf /"}, "cwd": ROOT}
    assert hook(monkeypatch, payload) == 2
    assert "agt guard: refused" in capsys.readouterr().err


def test_hook_allows_other_tools_and_safe_commands(monkeypatch):
    assert hook(monkeypatch, {"tool_name": "Edit", "tool_input": {}, "cwd": ROOT}) == 0
    payload = {"tool_name": "Bash", "tool_input": {"command": "rm -rf build"}, "cwd": ROOT}
    assert hook(monkeypatch, payload) == 0


def test_hook_root_defaults_to_the_git_toplevel_of_cwd(monkeypatch, repo):
    sub = repo.main / "src"
    sub.mkdir()
    payload = {"tool_name": "Bash", "tool_input": {"command": "rm -rf ../dist"}, "cwd": str(sub)}
    assert hook(monkeypatch, payload, env_root=None) == 0
    payload["tool_input"]["command"] = "rm -rf ../../x"
    assert hook(monkeypatch, payload, env_root=None) == 2


def test_settings_json_wires_the_hook():
    settings = json.loads(guard.settings_json())
    (entry,) = settings["hooks"]["PreToolUse"]
    assert entry["matcher"] == "Bash"
    assert entry["hooks"] == [{"type": "command", "command": "agt guard"}]
