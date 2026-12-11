"""agt.revive: the watcher restarts sessions that died mid-work (SPEC 7.3)."""

import json

import pytest

from agt import events, github, launch, pause, revive
from agt.errors import AgtError


@pytest.fixture(autouse=True)
def state_home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg"))


@pytest.fixture
def world(tmp_path):
    """A launch log, the set of live pids, and the restarts the reviver asks for."""
    live, restarts = set(), []
    launches = launch.Launches("o/r", alive=lambda pid, program: pid in live)
    results = []  # what each restart returns (or raises); default 0

    def relaunch(entry):
        restarts.append((entry["role"], entry["number"]))
        outcome = results.pop(0) if results else 0
        if isinstance(outcome, Exception):
            raise outcome
        if outcome == 0:  # a refused launch records nothing
            launches.record({**entry, "pid": 999, "auto": True, "at": f"r{len(restarts)}"})
        return outcome

    reviver = revive.Reviver(None, "o/r", launches=launches, relaunch=relaunch)
    return reviver, launches, live, restarts, results, tmp_path


def record(launches, tmp_path, n, *, role="engineer", pid=11, log="", worktree=True, at="t0"):
    wt = tmp_path / f"wt-{n}"
    if worktree:
        wt.mkdir(exist_ok=True)
    path = tmp_path / f"{role}-{n}-{at}.log"
    path.write_text(log)
    program = "codex" if role == "reviewer" else "claude"
    entry = {"role": role, "number": n, "pid": pid, "program": program, "at": at}
    launches.record({**entry, "worktree": str(wt), "log": str(path)})
    return path


DONE = json.dumps({"type": "result", "is_error": False, "result": "ok"})
FAILED = json.dumps({"type": "result", "is_error": True, "result": "limit reached"})


def test_a_dead_engineer_without_a_result_is_resumed(world, capsys):
    reviver, launches, _, restarts, _, tmp = world
    record(launches, tmp, 7, log='{"partial')
    reviver.tick()
    assert restarts == [("engineer", 7)]
    assert "REVIVE: engineer on #7 died mid-work" in capsys.readouterr().out


def test_a_failed_result_counts_as_died(world):
    reviver, launches, _, restarts, _, tmp = world
    record(launches, tmp, 7, log=FAILED)
    reviver.tick()
    assert restarts == [("engineer", 7)]


@pytest.mark.parametrize(
    ("kwargs", "why"),
    [
        ({"pid": 11, "log": ""}, "still running"),
        ({"log": DONE}, "ended by itself (done, or a question for the lead)"),
        ({"worktree": False}, "wt-done removed the worktree: the work is done"),
    ],
)
def test_sessions_that_did_not_die_are_left_alone(world, kwargs, why):
    reviver, launches, live, restarts, _, tmp = world
    live.add(11)
    if "pid" not in kwargs:
        live.clear()
    record(launches, tmp, 7, **kwargs)
    reviver.tick()
    assert restarts == [], why


def test_only_the_latest_launch_of_an_issue_counts(world):
    reviver, launches, _, restarts, _, tmp = world
    record(launches, tmp, 7, log="", at="t0")  # died, but superseded
    record(launches, tmp, 7, log=DONE, at="t1")
    reviver.tick()
    assert restarts == []


def test_a_dead_reviewer_is_restarted_unless_it_wrote_its_last_message(world):
    reviver, launches, _, restarts, _, tmp = world
    record(launches, tmp, 12, role="reviewer", worktree=False)
    log = record(launches, tmp, 13, role="reviewer", worktree=False)
    launch.last_message(log).write_text("Approved.")
    reviver.tick()
    assert restarts == [("reviewer", 12)]


def test_after_max_restarts_the_lead_decides(world, capsys):
    reviver, launches, _, restarts, _, tmp = world
    record(launches, tmp, 7)
    for _ in range(revive.MAX_AUTO + 2):
        reviver.tick()  # each restart "dies" at once: pid 999 isn't live, its log is empty
    assert len(restarts) == revive.MAX_AUTO
    (event,) = events.Queue("o/r").pending()
    assert (event["kind"], event["number"]) == ("session-died", 7)
    assert "died 3 time(s) in a row" in event["data"]["reason"]


@pytest.mark.parametrize("outcome", [1, AgtError("no issue-7-* branch")])
def test_a_refused_or_failed_restart_goes_to_the_lead_once(world, outcome):
    reviver, launches, _, restarts, results, tmp = world
    record(launches, tmp, 7)
    results.append(outcome)
    reviver.tick()
    reviver.tick()
    assert len(restarts) == 1  # not retried every poll
    (event,) = events.Queue("o/r").pending()
    assert event["kind"] == "session-died"


def test_nothing_is_restarted_while_paused(world):
    reviver, launches, _, restarts, _, tmp = world
    record(launches, tmp, 7)
    pause.run("o/r", pause=True)
    reviver.tick()
    assert restarts == []


def test_a_github_error_is_retried_at_the_next_poll(world):
    reviver, launches, _, restarts, results, tmp = world
    record(launches, tmp, 7)
    results.append(github.GitHubError("cannot reach GitHub", 0))
    reviver.tick()
    assert events.Queue("o/r").pending() == []
    reviver.tick()
    assert len(restarts) == 2


@pytest.fixture
def queued(tmp_path):
    """A reviver with a live engineer for #7 and a pr-feedback launch waiting on it."""
    live, asked, results = {11}, [], []
    launches = launch.Launches("o/r", alive=lambda pid, program: pid in live)

    def relaunch(entry):
        asked.append((entry["role"], entry["number"], entry.get("mode")))
        outcome = results.pop(0) if results else 0
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    record(launches, tmp_path, 7, log=DONE)  # ends cleanly once no longer live
    launch.wait_for("o/r", "engineer", 7, "pr-feedback")
    reviver = revive.Reviver(None, "o/r", launches=launches, relaunch=relaunch)
    return reviver, live, asked, results


def test_a_waiting_launch_starts_once_the_running_session_ends(queued, capsys):
    reviver, live, asked, _ = queued
    reviver.tick()
    assert asked == []  # the session it waits on is still running
    live.clear()
    reviver.tick()
    reviver.tick()
    assert asked == [("engineer", 7, "pr-feedback")]  # once, not every poll
    assert launch.waiting("o/r") == []
    assert "LAUNCH: engineer on #7 (pr-feedback), queued while" in capsys.readouterr().out


def test_a_waiting_launch_that_is_refused_goes_to_the_lead(queued):
    reviver, live, asked, results = queued
    live.clear()
    results.append(1)
    reviver.tick()
    (event,) = events.Queue("o/r").pending()
    assert (event["kind"], event["number"]) == ("session-died", 7)
    assert "queued launch (pr-feedback) was refused" in event["data"]["reason"]
    assert launch.waiting("o/r") == []


def test_a_waiting_launch_is_kept_on_a_github_error(queued):
    reviver, live, asked, results = queued
    live.clear()
    results.append(github.GitHubError("cannot reach GitHub", 0))
    reviver.tick()
    assert launch.waiting("o/r") != [] and events.Queue("o/r").pending() == []
    reviver.tick()
    assert len(asked) == 2


def test_no_waiting_launch_starts_while_paused(queued):
    reviver, live, asked, _ = queued
    live.clear()
    pause.run("o/r", pause=True)
    reviver.tick()
    assert asked == []


def test_a_queued_re_review_keeps_again(monkeypatch):
    calls = []
    monkeypatch.setattr(launch, "reviewer", lambda gh, repo, n, **kw: calls.append(kw) or 0)
    reviver = revive.Reviver(None, "o/r")
    reviver._launch({"role": "reviewer", "number": 12, "mode": "again", "waiting": True})
    reviver._launch({"role": "reviewer", "number": 12})  # a revived review
    assert calls == [{"auto": True, "again": True}, {"auto": True, "again": False}]
