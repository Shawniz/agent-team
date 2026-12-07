"""agt.config: the port of common.sh's cfg / cfg_all (.agentconfig in git-config format)."""

import pytest

from agt import config
from agt.errors import AgtError


def test_no_config_file_gives_defaults(repo):
    assert config.find_config() is None
    assert config.cfg("pr.maxLines", "500") == "500"
    assert config.cfg_all("pr.exclude", ["*.lock", "*.snap"]) == ["*.lock", "*.snap"]


def test_outside_a_repo_there_is_no_config(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert config.find_config() is None


def test_reads_values_with_git_config_semantics(repo):
    (repo.main / ".agentconfig").write_text(
        "# comment\n[PR]\n\tMaxLines = 300  ; trailing comment\n[check]\n\tcommand = make check\n"
    )
    assert config.cfg("pr.maxlines", "500") == "300"
    assert config.cfg("check.command", "") == "make check"
    assert config.cfg("check.fast", "") == ""


def test_multi_valued_key_replaces_defaults(repo):
    (repo.main / ".agentconfig").write_text("[pr]\n\texclude = *.gen.go\n\texclude = docs/*\n")
    assert config.cfg_all("pr.exclude", ["*.lock"]) == ["*.gen.go", "docs/*"]


def test_worktree_reads_main_checkout_config(repo, monkeypatch):
    wt = repo.add_worktree("feature/x")
    (repo.main / ".agentconfig").write_text("[pr]\n\tmaxLines = 300\n")
    monkeypatch.chdir(wt)
    assert config.find_config() == repo.main / ".agentconfig"
    assert config.cfg("pr.maxLines", "500") == "300"


def test_worktree_config_wins_over_main_checkout(repo, monkeypatch):
    wt = repo.add_worktree("feature/x")
    (repo.main / ".agentconfig").write_text("[pr]\n\tmaxLines = 300\n")
    (wt / ".agentconfig").write_text("[pr]\n\tmaxLines = 200\n")
    monkeypatch.chdir(wt)
    assert config.find_config() == wt / ".agentconfig"
    assert config.cfg("pr.maxLines", "500") == "200"


def test_malformed_config_is_an_error_not_a_default(repo):
    (repo.main / ".agentconfig").write_text("[pr\n\tmaxLines = 300\n")
    with pytest.raises(AgtError, match=r"\.agentconfig"):
        config.cfg("pr.maxLines", "500")
    with pytest.raises(AgtError, match=r"\.agentconfig"):
        config.cfg_all("pr.exclude", [])
