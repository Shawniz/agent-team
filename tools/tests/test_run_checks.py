"""run-checks characterization tests (parity with legacy: docs/decisions.md)."""

import pytest

CONFIG = """[check]
\tcommand = pwd && echo full && exit 3
\tfast = echo fast
\tfix = echo fix
"""


def test_outside_a_repo(run_tool, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    r = run_tool("run-checks")
    assert (r.returncode, r.stderr) == (1, "error: not inside a git repository\n")


@pytest.mark.parametrize(
    ("args", "message"),
    [
        ([], "no check.command in .agentconfig; add one (e.g. command = make check)"),
        (
            ["--fix"],
            "no check.fix in .agentconfig; fix failures by hand or add one (e.g. fix = make fix)",
        ),
        (["--bogus"], "unknown argument: --bogus (use --fast, --fix, --test or nothing)"),
    ],
)
def test_errors(run_tool, repo, args, message):
    r = run_tool("run-checks", *args)
    assert (r.returncode, r.stdout, r.stderr) == (1, "", f"error: {message}\n")


def test_fast_without_a_fast_check_does_nothing(run_tool, repo):
    r = run_tool("run-checks", "--fast")
    assert (r.returncode, r.stdout, r.stderr) == (0, "", "")


def test_full_suite_runs_at_toplevel_and_keeps_its_exit_code(run_tool, repo, monkeypatch):
    (repo.main / ".agentconfig").write_text(CONFIG)
    (repo.main / "sub").mkdir()
    monkeypatch.chdir(repo.main / "sub")
    r = run_tool("run-checks")
    assert (r.returncode, r.stdout) == (3, f"+ pwd && echo full && exit 3\n{repo.main}\nfull\n")


@pytest.mark.parametrize(("flag", "word"), [("--fast", "fast"), ("--fix", "fix")])
def test_fast_and_fix(run_tool, repo, flag, word):
    (repo.main / ".agentconfig").write_text(CONFIG)
    r = run_tool("run-checks", flag)
    assert (r.returncode, r.stdout) == (0, f"+ echo {word}\n{word}\n")


def test_test_runs_the_test_command_with_the_given_arguments(run_tool, repo):
    (repo.main / ".agentconfig").write_text(CONFIG + "\ttest = echo test\n")
    r = run_tool("run-checks", "--test", "tests/test_cli.py::test_age", "-k", "two words")
    assert (r.returncode, r.stdout) == (
        0,
        "+ echo test tests/test_cli.py::test_age -k 'two words'\n"
        "test tests/test_cli.py::test_age -k two words\n",
    )


def test_test_without_a_test_command_is_an_error(run_tool, repo):
    (repo.main / ".agentconfig").write_text(CONFIG)
    r = run_tool("run-checks", "--test", "x")
    assert (r.returncode, r.stdout) == (1, "")
    assert r.stderr == (
        "error: no check.test in .agentconfig; run the full suite (run-checks) "
        "or add one (e.g. test = uv run pytest)\n"
    )


def test_only_test_takes_arguments(run_tool, repo):
    (repo.main / ".agentconfig").write_text(CONFIG)
    r = run_tool("run-checks", "--fast", "x")
    assert (r.returncode, r.stderr) == (1, "error: only --test takes arguments\n")
