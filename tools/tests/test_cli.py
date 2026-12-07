import shutil
import subprocess
from importlib.metadata import distribution, version

import pytest

from agt import cli
from agt.errors import AgtError


def test_version_flag_prints_package_version(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["--version"])
    assert exc.value.code == 0
    assert capsys.readouterr().out.strip() == f"agt {version('agt')}"


def test_no_command_is_a_usage_error(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main([])
    assert exc.value.code == 2
    assert "usage: agt" in capsys.readouterr().err


def test_unknown_command_is_a_usage_error(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["no-such-command"])
    assert exc.value.code == 2
    assert "invalid choice" in capsys.readouterr().err


def test_console_script_is_installed():
    exe = shutil.which("agt")
    assert exe is not None, "agt console script not on PATH"
    r = subprocess.run([exe, "--version"], capture_output=True, text=True, check=False)
    assert r.returncode == 0
    assert r.stdout.strip() == f"agt {version('agt')}"


def test_agt_error_is_reported_with_its_exit_code(capsys):
    def handler() -> int:
        raise AgtError("no base branch", code=2)

    assert cli.guarded(handler) == 2
    assert capsys.readouterr().err == "error: no base branch\n"


def test_handler_exit_code_passes_through():
    assert cli.guarded(lambda: 0) == 0


def test_help_lists_ported_commands(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["--help"])
    assert exc.value.code == 0
    assert "issue-lint" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("cmd", "prog"), [(["agt", "issue-lint"], "agt issue-lint"), (["issue-lint"], "issue-lint")]
)
def test_subcommand_and_alias_run_the_same_command(cmd, prog):
    exe = shutil.which(cmd[0])
    assert exe is not None
    r = subprocess.run([exe, *cmd[1:], "--help"], capture_output=True, text=True, check=False)
    assert r.returncode == 0
    assert r.stdout.startswith(f"usage: {prog} [-h] [--file FILE]")


def test_every_command_is_installed_under_its_alias():
    scripts = {
        ep.name: ep.value
        for ep in distribution("agt").entry_points
        if ep.group == "console_scripts"
    }
    assert set(cli.ALIASES) <= set(cli.COMMANDS)
    expected = {name: f"agt.cli:{name.replace('-', '_')}" for name in cli.ALIASES}
    assert scripts == {"agt": "agt.cli:main", **expected}
    for name in scripts:
        assert shutil.which(name), f"{name} is not on PATH"
