"""agt.state and agt pause / resume: per-repo state on this machine (SPEC 7)."""

import pytest

from agt import pause, state
from agt.errors import AgtError


@pytest.fixture(autouse=True)
def state_home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg"))
    return tmp_path / "xdg"


def test_state_dir_is_per_repo_under_xdg_state_home(state_home):
    d = state.repo_dir("Acme/Web")
    assert d == state_home / "agt" / "Acme" / "Web"
    assert d.is_dir()


def test_state_dir_defaults_to_local_state(monkeypatch, tmp_path):
    monkeypatch.delenv("XDG_STATE_HOME")
    monkeypatch.setenv("HOME", str(tmp_path))
    assert state.repo_dir("o/r") == tmp_path / ".local" / "state" / "agt" / "o" / "r"


@pytest.mark.parametrize("repo", ["o", "o/r/x", "../r", "o/..", ""])
def test_state_dir_needs_owner_and_name(repo):
    with pytest.raises(AgtError, match="owner/name"):
        state.repo_dir(repo)


def test_pause_and_resume(capsys):
    assert not state.paused("o/r")
    assert pause.run("o/r", pause=True) == 0
    assert state.paused("o/r")
    assert not state.paused("o/other")
    assert pause.run("o/r", pause=True) == 0
    assert pause.run("o/r", pause=False) == 0
    assert not state.paused("o/r")
    assert pause.run("o/r", pause=False) == 0
    assert capsys.readouterr().out == (
        "PAUSED: o/r: no new launches until `agt resume`\n"
        "PAUSED: o/r (already)\n"
        "RESUMED: o/r: launches allowed\n"
        "RESUMED: o/r (was not paused)\n"
    )


def test_resume_queues_an_event_so_the_lead_picks_up_skipped_work():
    from agt import events

    pause.run("o/r", pause=True)
    pause.run("o/r", pause=False)
    pause.run("o/r", pause=False)  # not paused: nothing new
    pause.run("o/r", pause=True)
    pause.run("o/r", pause=False)
    resumed = [e for e in events.Queue("o/r").pending() if e["kind"] == "resumed"]
    assert len(resumed) == 2
    assert resumed[0]["number"] == 0


def test_cli_takes_repo_or_origin(monkeypatch):
    seen = []
    monkeypatch.setattr(pause.gitutil, "github_repo", lambda: "o/origin")
    monkeypatch.setattr(pause, "run", lambda repo, pause: seen.append((repo, pause)) or 0)
    pause.main([])
    pause.main(["--repo", "o/r"])
    pause.resume_main([])
    assert seen == [("o/origin", True), ("o/r", True), ("o/origin", False)]
