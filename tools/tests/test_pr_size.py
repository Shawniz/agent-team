"""pr-size characterization tests (parity with legacy: docs/decisions.md)."""

import pytest


def lines(n: int) -> str:
    return "".join(f"line {i}\n" for i in range(n))


@pytest.fixture
def branch(repo):
    """A feature branch in the main checkout; files added to it are committed."""
    repo.git("switch", "-q", "-c", "feature")

    def add(files: dict[str, str | bytes]) -> None:
        for name, content in files.items():
            path = repo.main / name
            path.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(content, bytes):
                path.write_bytes(content)
            else:
                path.write_text(content)
        repo.git("add", *files)
        repo.git("commit", "-q", "-m", "change")

    return add


def test_no_changes(run_tool, branch):
    r = run_tool("pr-size")
    assert (r.returncode, r.stdout) == (
        0,
        "Diff vs origin/main: 0 lines changed (limit 500; 0 excluded/binary files)\nOK\n",
    )


def test_counts_added_and_deleted_lines_largest_first(run_tool, branch):
    branch({"a.py": lines(3), "b.py": lines(10), "README.md": "changed\n"})
    r = run_tool("pr-size")
    assert (r.returncode, r.stdout) == (
        0,
        "Diff vs origin/main: 15 lines changed (limit 500; 0 excluded/binary files)\n"
        "    10  b.py\n     3  a.py\n     2  README.md\nOK\n",
    )


@pytest.mark.parametrize(("limit", "code"), [(13, 0), (12, 1)])
def test_budget_from_agentconfig(run_tool, repo, branch, limit, code):
    (repo.main / ".agentconfig").write_text(f"[pr]\n\tmaxLines = {limit}\n")
    branch({"a.py": lines(13)})
    r = run_tool("pr-size")
    assert r.returncode == code
    assert r.stdout.startswith(f"Diff vs origin/main: 13 lines changed (limit {limit}; ")
    tail = "\nOVER BUDGET by 1 lines. Split the work before opening a PR.\n" if code else "OK\n"
    assert r.stdout.endswith(tail)


def test_default_excludes_and_binary_files(run_tool, branch):
    branch(
        {
            "uv.lock": lines(50),
            "web/package-lock.json": lines(50),
            "static/app.min.js": lines(50),
            "tests/__snapshots__/a.snap": lines(50),
            "logo.png": b"\x89PNG\x00\x01\x02",
            "app.py": lines(4),
        }
    )
    r = run_tool("pr-size")
    assert r.stdout == (
        "Diff vs origin/main: 4 lines changed (limit 500; 5 excluded/binary files)\n"
        "     4  app.py\nOK\n"
    )


def test_custom_excludes_replace_defaults_and_star_crosses_slashes(run_tool, repo, branch):
    (repo.main / ".agentconfig").write_text("[pr]\n\texclude = docs/*\n")
    branch({"docs/deep/guide.md": lines(40), "uv.lock": lines(2)})
    r = run_tool("pr-size")
    assert r.stdout == (
        "Diff vs origin/main: 2 lines changed (limit 500; 1 excluded/binary files)\n"
        "     2  uv.lock\nOK\n"
    )


def test_only_the_ten_largest_files_are_listed(run_tool, branch):
    branch({f"f{n:02}.py": lines(n) for n in range(1, 13)})
    out = run_tool("pr-size").stdout.splitlines()
    assert out[1:] == [f"{n:6}  f{n:02}.py" for n in range(12, 2, -1)] + ["OK"]


def test_base_flag(run_tool, branch):
    branch({"a.py": lines(1)})
    r = run_tool("pr-size", "--base", "main")
    assert r.stdout.startswith("Diff vs main: 1 lines changed")


def test_unknown_argument(run_tool, branch):
    r = run_tool("pr-size", "--bogus")
    assert (r.returncode, r.stderr) == (1, "error: unknown argument: --bogus\n")


def test_unknown_base_is_an_error(run_tool, branch):
    r = run_tool("pr-size", "--base", "no-such-ref")
    assert r.returncode == 1
    assert r.stderr.startswith("error: git diff --numstat no-such-ref...HEAD failed: ")
