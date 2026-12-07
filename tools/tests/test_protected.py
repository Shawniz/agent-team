"""agt protected: flag files under .agentconfig protected.path globs."""


def test_nothing_protected(run_tool, repo):
    r = run_tool("agt", "protected", "src/app.py", "README.md")
    assert (r.returncode, r.stdout) == (0, "OK: no protected paths\n")


def test_default_protected_paths(run_tool, repo):
    r = run_tool(
        "agt",
        "protected",
        "src/app.py",
        "db/migrations/0001_init.sql",
        ".github/workflows/ci.yml",
        "web/package.json",
        "auth/login.py",
    )
    assert r.returncode == 1
    assert r.stdout == (
        "PROTECTED: db/migrations/0001_init.sql (matches */migrations/*)\n"
        "PROTECTED: .github/workflows/ci.yml (matches .github/*)\n"
        "PROTECTED: web/package.json (matches package.json)\n"
        "PROTECTED: auth/login.py (matches auth/*)\n"
    )


def test_configured_paths_replace_defaults(run_tool, repo):
    (repo.main / ".agentconfig").write_text("[protected]\n\tpath = schema/*\n\tpath = *.sql\n")
    r = run_tool("agt", "protected", "schema/v2/users.yml", "data/seed.sql", ".github/ci.yml")
    assert r.returncode == 1
    assert r.stdout == (
        "PROTECTED: schema/v2/users.yml (matches schema/*)\n"
        "PROTECTED: data/seed.sql (matches *.sql)\n"
    )


def test_needs_at_least_one_file(run_tool, repo):
    r = run_tool("agt", "protected")
    assert r.returncode == 2
    assert "usage: agt protected" in r.stderr
