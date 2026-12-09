"""agt.events and `agt events`: the watcher's local event queue (SPEC 7.1)."""

import json

import pytest

from agt import events
from agt.errors import AgtError


@pytest.fixture(autouse=True)
def state_home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg"))


@pytest.fixture
def queue():
    clock = iter(range(1000, 2000))
    return events.Queue("o/r", clock=lambda: next(clock))


def test_added_events_are_pending_oldest_first(queue):
    assert queue.add("ready", "ready:7", 7, {"title": "Fix login"})
    assert queue.add("needs-triage", "triage:3", 3)
    pending = queue.pending()
    assert [(e["kind"], e["number"]) for e in pending] == [("ready", 7), ("needs-triage", 3)]
    first = pending[0]
    assert first["repo"] == "o/r"
    assert first["key"] == "ready:7"
    assert first["data"] == {"title": "Fix login"}
    assert first["at"] == "1970-01-01T00:16:40Z"
    assert first["id"] == events.event_id("ready:7")


def test_a_key_is_queued_once_even_after_it_is_acked(queue):
    assert queue.add("ready", "ready:7", 7)
    assert not queue.add("ready", "ready:7", 7)
    queue.ack(events.event_id("ready:7"))
    assert not queue.add("ready", "ready:7", 7)
    assert queue.pending() == []


def test_ack_moves_an_event_to_done(queue):
    queue.add("ready", "ready:7", 7)
    eid = events.event_id("ready:7")
    assert queue.ack(eid) is True
    assert queue.ack(eid) is False  # already done
    assert queue.pending() == []
    assert (queue.dir / "done" / f"{eid}.json").is_file()


def test_ack_of_an_unknown_id_is_an_error(queue):
    with pytest.raises(AgtError, match="no event abc"):
        queue.ack("abc")


def test_ids_are_short_and_stable():
    assert events.event_id("ready:7") == events.event_id("ready:7")
    assert events.event_id("ready:7") != events.event_id("ready:8")
    assert len(events.event_id("ready:7")) == 12


def test_queue_survives_a_new_process(queue):
    queue.add("ready", "ready:7", 7)
    again = events.Queue("o/r")
    assert [e["key"] for e in again.pending()] == ["ready:7"]
    assert not again.add("ready", "ready:7", 7)


def test_no_temporary_files_are_left_behind(queue):
    queue.add("ready", "ready:7", 7)
    names = {p.name for p in queue.dir.iterdir()}
    assert names == {"done", f"{events.event_id('ready:7')}.json"}


def test_cli_lists_pending_events(queue, capsys):
    queue.add("ready", "ready:7", 7, {"title": "Fix login"})
    queue.add("review", "review:12:abc", 12)
    assert events.main(["--repo", "o/r"]) == 0
    a, b = events.event_id("ready:7"), events.event_id("review:12:abc")
    assert capsys.readouterr().out == f"{a} ready #7\n{b} review #12\n"


def test_cli_says_when_the_queue_is_empty(capsys):
    assert events.main(["--repo", "o/r"]) == 0
    assert capsys.readouterr().out == "no pending events for o/r\n"


def test_cli_prints_json_for_the_lead(queue, capsys):
    queue.add("ready", "ready:7", 7)
    assert events.main(["--repo", "o/r", "--json"]) == 0
    assert [e["key"] for e in json.loads(capsys.readouterr().out)] == ["ready:7"]


def test_cli_acks_events(queue, capsys):
    queue.add("ready", "ready:7", 7)
    queue.add("ready", "ready:8", 8)
    a, b = events.event_id("ready:7"), events.event_id("ready:8")
    assert events.main(["--repo", "o/r", "--ack", a, b]) == 0
    assert capsys.readouterr().out == f"ACKED: {a}\nACKED: {b}\n"
    assert events.main(["--repo", "o/r", "--ack", a]) == 0
    assert capsys.readouterr().out == f"ACKED: {a} (already)\n"
    assert queue.pending() == []


def test_events_in_the_same_second_keep_their_order(queue):
    same = events.Queue("o/r", clock=lambda: 1000.0)
    keys = [f"k{i}" for i in range(20)]
    for key in keys:
        same.add("ready", key, 1)
    assert [e["key"] for e in same.pending()] == keys
