"""revive: restart sessions that died mid-work (SPEC 7.3).

`agt watch` calls `Reviver.tick()` after each poll. A session died mid-work when, for the
latest launch of its issue or PR, the process is gone, its log shows no successful end
(agt.launch.finished), and, for an engineer, its worktree still exists (`wt-done` removes
it when the work is done; a session that sent the lead a question ends successfully). Such
a session is restarted: `agt launch engineer <N> resume`, or `agt launch reviewer <PR>`.
After MAX_AUTO restarts in a row, or a restart that fails, it queues a `session-died`
event instead, and the lead decides; a GitHub error (no network yet after waking) is just
retried at the next poll. Nothing is restarted while paused.

It also starts launches that were refused because the issue's or PR's session was still
running (agt.launch.waiting), once that session has ended; a refusal then goes to the lead
as `session-died`.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from agt import events, github, launch, state
from agt.errors import AgtError

MAX_AUTO = 2


class Reviver:
    def __init__(
        self,
        gh: github.GitHub,
        repo: str,
        *,
        launches: launch.Launches | None = None,
        relaunch: Callable[..., int] | None = None,
    ) -> None:
        self.gh = gh
        self.repo = repo
        self.launches = launches or launch.Launches(repo)
        self.queue = events.Queue(repo)
        self._relaunch = relaunch or self._launch

    def _launch(self, entry: dict) -> int:
        if entry["role"] == "reviewer":
            again = entry.get("waiting", False) and entry.get("mode") == "again"
            return launch.reviewer(self.gh, self.repo, entry["number"], auto=True, again=again)
        mode = entry["mode"] if entry.get("waiting") else "resume"
        return launch.engineer(self.gh, self.repo, entry["number"], mode, auto=True)

    def dead(self) -> list[dict]:
        """The latest launch per (role, number), where that session died mid-work."""
        latest: dict[tuple[str, int], dict] = {}
        for entry in self.launches.entries():
            latest[(entry["role"], entry["number"])] = entry
        return [
            e
            for e in latest.values()
            if not self.launches.is_alive(e)
            and not launch.finished(e)
            and (e["role"] != "engineer" or Path(e["worktree"]).is_dir())
        ]

    def _restarts(self, entry: dict) -> int:
        """How many automatic restarts in a row this session's issue or PR has had."""
        same = [
            e
            for e in self.launches.entries()
            if (e["role"], e["number"]) == (entry["role"], entry["number"])
        ]
        count = 0
        for e in reversed(same):
            if not e.get("auto"):
                break
            count += 1
        return count

    def tick(self) -> None:
        if state.paused(self.repo):
            return
        self._start_waiting()
        for entry in self.dead():
            role, n = entry["role"], entry["number"]
            key = f"session-died:{role}:{n}:{entry['at']}"
            if self.queue.seen(key):
                continue  # handed to the lead already
            restarts = self._restarts(entry)
            reason = f"died {restarts + 1} time(s) in a row" if restarts >= MAX_AUTO else ""
            if not reason:
                print(f"REVIVE: {role} on #{n} died mid-work; restarting", flush=True)
                try:
                    if self._relaunch(entry) == 0:
                        continue
                    reason = "the restart was refused"
                except github.GitHubError as e:  # e.g. no network yet after waking
                    print(f"REVIVE: #{n} not restarted yet ({e}); trying again next poll")
                    continue
                except AgtError as e:
                    reason = f"the restart failed: {e}"
            data = {"role": role, "log": entry["log"], "reason": reason}
            if self.queue.add("session-died", key, n, data):
                print(f"EVENT session-died #{n} ({role}: {reason})", flush=True)

    def _start_waiting(self) -> None:
        """Start each waiting launch whose issue's or PR's session has ended."""
        for item in launch.waiting(self.repo):
            role, n, mode = item["role"], item["number"], item["mode"]
            if any(e["number"] == n for e in self.launches.live(role)):
                continue
            what = f"{role} on #{n}" + (f" ({mode})" if mode else "")
            print(f"LAUNCH: {what}, queued while its last session ran", flush=True)
            try:
                result = self._relaunch({**item, "waiting": True})
            except github.GitHubError as e:  # e.g. no network yet after waking
                print(f"LAUNCH: #{n} not started yet ({e}); trying again next poll")
                continue
            except AgtError as e:
                result, reason = 1, f"the queued launch{f' ({mode})' if mode else ''} failed: {e}"
            else:
                reason = f"the queued launch{f' ({mode})' if mode else ''} was refused"
            launch.stop_waiting(self.repo, role, n)
            if result == 0:
                continue
            key = f"session-died:{role}:{n}:waiting:{len(self.launches.entries())}"
            data = {"role": role, "log": "", "reason": reason}
            if self.queue.add("session-died", key, n, data):
                print(f"EVENT session-died #{n} ({role}: {reason})", flush=True)
