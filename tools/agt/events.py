"""events: the watcher's local event queue, and the lead's view of it (SPEC 7.1).

    agt events [--repo owner/name] [--json]       list pending events, oldest first
    agt events [--repo owner/name] --ack <id>...  mark events handled

`agt watch` adds an event per change it sees; the lead lists them, handles each and acks it.
Each event is a JSON file in the repo's state folder (`events/<id>.json`, moved to
`events/done/` on ack). Its id is derived from a key naming the change (e.g. a PR and its
head SHA), so a change is queued once, even after it has been handled. The repo defaults to
the origin remote's.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

from agt import gitutil, state
from agt.errors import AgtError


def event_id(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()[:12]


class Queue:
    def __init__(self, repo: str, *, clock: Callable[[], float] = time.time) -> None:
        self.repo = repo
        self.dir = state.repo_dir(repo) / "events"
        self._done = self.dir / "done"
        self._done.mkdir(parents=True, exist_ok=True)
        self._clock = clock

    def seen(self, key: str) -> bool:
        """True if `key` was queued before (pending or done)."""
        name = f"{event_id(key)}.json"
        return (self.dir / name).exists() or (self._done / name).exists()

    def add(self, kind: str, key: str, number: int, data: dict | None = None) -> bool:
        """Queue a change; False if its key was queued before (pending or done)."""
        eid = event_id(key)
        name = f"{eid}.json"
        if self.seen(key):
            return False
        at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self._clock()))
        event = {
            "id": eid,
            "kind": kind,
            "key": key,
            "repo": self.repo,
            "number": number,
            "at": at,
            "queued_ns": time.time_ns(),  # orders events queued within the same second
            "data": data or {},
        }
        with tempfile.NamedTemporaryFile("w", dir=self.dir, suffix=".tmp", delete=False) as f:
            json.dump(event, f, indent=1)
        Path(f.name).replace(self.dir / name)
        return True

    def pending(self) -> list[dict]:
        found = [json.loads(p.read_text()) for p in self.dir.glob("*.json")]
        return sorted(found, key=lambda e: (e["at"], e.get("queued_ns", 0), e["id"]))

    def prune(self, max_age: float) -> int:
        """Delete handled events queued more than `max_age` seconds ago; return how many."""
        cutoff = self._clock() - max_age
        old = [p for p in self._done.glob("*.json") if p.stat().st_mtime < cutoff]
        for path in old:
            path.unlink()
        return len(old)

    def ack(self, eid: str) -> bool:
        """Mark an event handled; False if it already was."""
        name = f"{eid}.json"
        if (self._done / name).exists():
            return False
        if not (self.dir / name).exists():
            raise AgtError(f"no event {eid} for {self.repo}")
        (self.dir / name).replace(self._done / name)
        return True


def main(argv: list[str], prog: str = "agt events") -> int:
    parser = argparse.ArgumentParser(prog=prog, description=__doc__.splitlines()[0])
    parser.add_argument("--repo", help="owner/name (default: the origin remote's repo)")
    parser.add_argument("--json", action="store_true", help="print the events as JSON")
    parser.add_argument("--ack", nargs="+", metavar="id", help="mark these events handled")
    args = parser.parse_args(argv)
    queue = Queue(args.repo or gitutil.github_repo())
    if args.ack:
        for eid in args.ack:
            print(f"ACKED: {eid}" + ("" if queue.ack(eid) else " (already)"))
        return 0
    pending = queue.pending()
    if args.json:
        print(json.dumps(pending, indent=1))
        return 0
    if not pending:
        print(f"no pending events for {queue.repo}")
    for event in pending:
        print(f"{event['id']} {event['kind']} #{event['number']}")
    return 0
