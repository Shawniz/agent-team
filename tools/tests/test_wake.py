"""agt.wake: the watcher starts one headless lead session for pending events (SPEC 7.1)."""

import json
from pathlib import Path

import pytest

from agt import events, wake


@pytest.fixture(autouse=True)
def state_home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg"))


class FakeProc:
    def __init__(self, log_path, result):
        self.log_path, self.result, self.returncode = log_path, result, None

    def poll(self):
        return self.returncode

    def exit(self, code, is_error=False):
        Path(self.log_path).write_text(json.dumps({"is_error": is_error, "result": self.result}))
        self.returncode = code


class Starter:
    def __init__(self):
        self.calls = []

    def __call__(self, cmd, *, cwd, env, stdout, stderr, stdin):
        proc = FakeProc(stdout.name, "done")
        self.calls.append({"cmd": cmd, "cwd": cwd, "env": env, "proc": proc})
        return proc


@pytest.fixture
def setup(tmp_path):
    now = [1000.0]
    starter = Starter()
    queue = events.Queue("o/r")
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / "gh").write_text("#!/bin/sh\n")
    (tmp_path / "bin" / "gh").chmod(0o755)
    env = {"PATH": str(tmp_path / "bin")}
    lead = wake.LeadRunner(
        queue, checkout=tmp_path / "proj", start=starter, clock=lambda: now[0], env=env
    )
    return lead, queue, starter, now


def test_nothing_pending_starts_nothing(setup):
    lead, _, starter, _ = setup
    lead.tick()
    assert starter.calls == []


def test_pending_events_start_one_lead_with_them_in_the_prompt(setup, tmp_path, capsys):
    lead, queue, starter, _ = setup
    queue.add("ready", "ready:7:t", 7)
    queue.add("to-lead", "to-lead:100", 9)
    lead.tick()
    (call,) = starter.calls
    prompt = call["cmd"][2]
    assert prompt.startswith("/lead ")
    listed = json.loads(prompt[prompt.index("[") :])
    assert [e["key"] for e in listed] == ["ready:7:t", "to-lead:100"]
    assert call["cwd"] == tmp_path / "proj"
    assert call["env"]["AGT_GUARD_ROOT"] == str(tmp_path / "proj")
    assert "LEAD started: 2 events" in capsys.readouterr().out
    lead.tick()  # still running: no second lead
    assert len(starter.calls) == 1


def test_success_acks_only_the_events_the_lead_was_given(setup):
    lead, queue, starter, _ = setup
    queue.add("ready", "ready:7:t", 7)
    lead.tick()
    queue.add("ready", "ready:8:t", 8)  # arrived while the lead ran
    starter.calls[0]["proc"].exit(0)
    lead.tick()
    assert [e["key"] for e in queue.pending()] == ["ready:8:t"]
    assert len(starter.calls) == 2  # and the newcomer starts the next lead right away


@pytest.mark.parametrize(("code", "is_error"), [(1, False), (0, True)])
def test_failure_keeps_the_events_and_backs_off(setup, capsys, code, is_error):
    lead, queue, starter, now = setup
    queue.add("ready", "ready:7:t", 7)
    lead.tick()
    starter.calls[0]["proc"].exit(code, is_error=is_error)
    lead.tick()
    assert len(queue.pending()) == 1
    assert len(starter.calls) == 1
    assert "LEAD failed" in capsys.readouterr().out
    now[0] += wake.BACKOFF - 1
    lead.tick()
    assert len(starter.calls) == 1
    now[0] += 2
    lead.tick()
    assert len(starter.calls) == 2
    starter.calls[1]["proc"].exit(1)
    lead.tick()
    now[0] += wake.BACKOFF + 1  # the second failure waits twice as long
    lead.tick()
    assert len(starter.calls) == 2


def test_each_run_is_logged(setup):
    lead, queue, starter, _ = setup
    queue.add("ready", "ready:7:t", 7)
    lead.tick()
    starter.calls[0]["proc"].exit(0)
    lead.tick()
    (log,) = list((queue.dir.parent / "lead").glob("*.json"))
    assert json.loads(log.read_text())["result"] == "done"
