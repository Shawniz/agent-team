"""wake: start one headless lead session when events are pending (SPEC 7.1).

`agt watch` calls `LeadRunner.tick()` after each poll. With events pending and no lead
running, it starts `claude -p "/lead <events as JSON>"` in the project's main checkout (see
agt.session: auto mode, agt guard, no personal GitHub access), logging its JSON result to
`<state>/lead/<time>.json`. When the session ends successfully the events it was given are
acked; events that arrived meanwhile start the next session. A failed session leaves its
events pending and the next one waits BACKOFF seconds, doubling per failure up to
MAX_BACKOFF, so a broken setup doesn't start a paid session every minute.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
from collections.abc import Callable
from pathlib import Path

from agt import events, session

BACKOFF = 600.0
MAX_BACKOFF = 4 * 3600.0


class LeadRunner:
    def __init__(
        self,
        queue: events.Queue,
        *,
        checkout: Path,
        start: Callable[..., subprocess.Popen] = subprocess.Popen,
        clock: Callable[[], float] = time.time,
        env: dict[str, str] | None = None,
    ) -> None:
        self.queue = queue
        self.checkout = checkout
        self.state = queue.dir.parent
        self._start = start
        self._clock = clock
        self._env = dict(os.environ) if env is None else env
        self._proc: subprocess.Popen | None = None
        self._log: Path | None = None
        self._batch: list[str] = []
        self._failures = 0
        self._retry_at = 0.0

    def tick(self) -> None:
        if self._proc is not None:
            if self._proc.poll() is None:
                return
            self._finish()
        if self._clock() < self._retry_at:
            return
        pending = self.queue.pending()
        if pending:
            self._begin(pending)

    def _begin(self, pending: list[dict]) -> None:
        stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(self._clock()))
        logs = self.state / "lead"
        logs.mkdir(exist_ok=True)
        self._log = logs / f"{stamp}.json"
        prompt = "/lead Events from agt watch, oldest first:\n" + json.dumps(pending, indent=1)
        env = session.environment(self._env, role="lead", root=self.checkout, state=self.state)
        with self._log.open("w") as log:  # the session writes to its own copy
            self._proc = self._start(
                session.claude_command(prompt, name=f"agt lead {stamp}"),
                cwd=self.checkout,
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
            )
        self._batch = [e["id"] for e in pending]
        print(f"LEAD started: {len(pending)} events (log {self._log})", flush=True)

    def _finish(self) -> None:
        assert self._proc is not None and self._log is not None
        code = self._proc.returncode
        output = self._log.read_text()
        self._proc = None
        try:
            is_error = json.loads(output).get("is_error", True)
        except ValueError:
            is_error = True
        if code == 0 and not is_error:
            for eid in self._batch:
                self.queue.ack(eid)
            self._failures = 0
            print(f"LEAD done: {len(self._batch)} events handled", flush=True)
            return
        self._failures += 1
        wait = min(BACKOFF * 2 ** (self._failures - 1), MAX_BACKOFF)
        self._retry_at = self._clock() + wait
        print(
            f"LEAD failed (exit {code}); events kept, next try in {wait / 60:g} min "
            f"(log {self._log})",
            flush=True,
        )
