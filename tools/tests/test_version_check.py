"""agt version-check, and the pin check every project command runs first."""

from importlib.metadata import version

import pytest

INSTALLED = version("agt")
MAJOR_MINOR = ".".join(INSTALLED.split(".")[:2])


def pin(repo, value: str) -> None:
    (repo.main / ".agentconfig").write_text(f"[agt]\n\tversion = {value}\n")


@pytest.mark.parametrize("value", [MAJOR_MINOR, INSTALLED])
def test_matching_pin(run_tool, repo, value):
    pin(repo, value)
    r = run_tool("agt", "version-check")
    assert (r.returncode, r.stdout) == (0, f"OK: agt {INSTALLED} matches agt.version = {value}\n")


@pytest.mark.parametrize("value", ["9.9", f"{MAJOR_MINOR}.999"])
def test_mismatched_pin(run_tool, repo, value):
    pin(repo, value)
    r = run_tool("agt", "version-check")
    assert r.returncode == 1
    assert r.stderr.startswith(
        f"error: agt {INSTALLED} is installed but .agentconfig pins agt.version = {value}; "
        f'install it: uv tool install --force "git+'
    )
    assert f"@v{value}#subdirectory=tools" in r.stderr


def test_malformed_pin(run_tool, repo):
    pin(repo, "latest")
    r = run_tool("agt", "version-check")
    assert (r.returncode, r.stderr) == (
        1,
        "error: agt.version = latest in .agentconfig is not X.Y or X.Y.Z\n",
    )


def test_unpinned_project(run_tool, repo):
    (repo.main / ".agentconfig").write_text("[pr]\n\tmaxLines = 400\n")
    r = run_tool("agt", "version-check")
    assert (r.returncode, r.stderr) == (
        1,
        f"error: .agentconfig has no agt.version; pin one (e.g. [agt] version = {MAJOR_MINOR})\n",
    )


def test_not_a_project(run_tool, repo):
    r = run_tool("agt", "version-check")
    assert (r.returncode, r.stderr) == (1, "error: no .agentconfig: this is not an agt project\n")


@pytest.mark.parametrize("cmd", [["agt", "pr-size"], ["pr-size"]])
def test_mismatch_blocks_other_commands(run_tool, repo, cmd):
    pin(repo, "9.9")
    r = run_tool(*cmd)
    assert r.returncode == 1
    assert r.stdout == ""
    assert "pins agt.version = 9.9" in r.stderr


def test_unpinned_or_missing_config_does_not_block_other_commands(run_tool, repo):
    assert run_tool("pr-size").returncode == 0
    (repo.main / ".agentconfig").write_text("[pr]\n\tmaxLines = 400\n")
    assert run_tool("pr-size").returncode == 0


@pytest.mark.parametrize("command", ["install", "setup"])
def test_commands_not_about_this_project_skip_the_pin(run_tool, repo, command):
    pin(repo, "9.9")
    r = run_tool("agt", command, "--help")
    assert (r.returncode, r.stderr) == (0, "")
