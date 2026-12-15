"""watch: poll GitHub and queue what needs the lead (SPEC 7.1).

    agt watch [--repo owner/name] [--once]

Runs in the foreground, polling every `watch.interval` seconds (default 60) as the lead's
bot. Each change becomes an event in the repo's queue (`agt events`):

    needs-triage    an open issue labelled needs-triage
    ready           an open issue labelled ready with no in-progress:* claim
    to-lead         an engineer-bot comment starting with **To the lead**
    owner-answered  the owner commented on a needs-owner or needs-owner-merge item, or
                    removed its label
    owner-feedback  the owner commented on a PR (outside needs-owner), or reviewed it (a
                    review-thread reply is a review); not a bare approval
    pr-closed       a PR was merged or closed (data: merged); its review worktree is removed
    review-needed   an open, non-draft PR whose head SHA the reviewer bot hasn't reviewed
    review          a review submitted on an open PR (not the engineer's or the owner's)
    checks-done     every check run on an open PR's head SHA has completed
    main-red        a check failed on the default branch's head, once per red spell (data:
                    failed); main-green when it passes again. While red, `agt handoff` holds.
    (no event)      a PR's head moved since the last poll: the lead's handoffs for an older
                    head are hidden as outdated (`handoff.hide`), as the lead, whose they
                    are. A move isn't seen at a PR's first sight; a failure retries next poll
    pr-conflict     an open, non-draft PR can't be merged into its base (GitHub's
                    mergeable is false), once per head SHA; GitHub may need a poll or two
                    to work it out after the base moves
    capacity        an engineer slot is free (fewer live sessions than team.maxEngineers,
                    not paused) and ready issues are launchable: unclaimed, not needs-owner,
                    no open blocker (data: ready); once until the next launch. A slot
                    frees when a session ends, usually as its PR opens.

The first run looks at open issues and PRs only; after that each poll asks GitHub only for
issues and comments updated since the last one (a cursor saved in the state folder, with
the ETag cache), and reports reviews submitted since the first run. Open PRs are read in
full each poll; unchanged ones cost nothing (304). So a restart, or a laptop waking from
sleep, catches up from where it stopped; the overlap at the cursor is absorbed by the
queue's dedupe. A failed poll is reported and retried at the next interval. Handled
events older than `watch.keepDays` (default 7) are pruned hourly.
"""

from __future__ import annotations

import argparse
import json
import tempfile
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import quote

from agt import apps, config, events, github, gitutil, handoff, launch, revive, state, wake
from agt.claim import PREFIX as CLAIM_PREFIX
from agt.errors import AgtError
from agt.escalate import LABELS

TO_LEAD = "**To the lead**"
CURSOR = "watch.json"
ETAGS = "etags.json"
DAY = 24 * 3600
PRUNE_EVERY = 3600
RENEW_BEFORE = timedelta(minutes=10)
ESCALATED = set(LABELS)


def _iso(t: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def _labels(item: dict) -> set[str]:
    return {lab["name"].lower() for lab in item["labels"]}


def launchable(issue: dict) -> bool:
    """An unclaimed issue `agt launch engineer` won't refuse: not escalated, no open blocker."""
    labels = _labels(issue)
    return (
        not any(x.startswith(CLAIM_PREFIX) for x in labels)
        and "needs-owner" not in labels
        and not issue.get("issue_dependencies_summary", {}).get("blocked_by")  # open only
    )


class Watcher:
    def __init__(
        self,
        gh: github.GitHub,
        repo: str,
        *,
        lead: str,
        engineer: str,
        reviewer: str,
        owner: str,
        clock: Callable[[], float] = time.time,
        closed: Callable[[int], None] = lambda n: None,
    ) -> None:
        self.gh = gh
        self.repo = repo
        self.lead = lead  # the lead bot's login (this watcher's own)
        self.engineer = engineer  # the engineer bot's login
        self.reviewer = reviewer  # the reviewer bot's login
        self.owner = owner
        self.closed = closed  # run once per closed PR (removes its review worktree)
        self.queue = events.Queue(repo)
        self.state = state.repo_dir(repo)
        self._clock = clock
        self.cursor = self._load_cursor()
        self.watch_base = True  # the default branch's checks (main-red / main-green)
        self.slots = lambda: engineer_slots(repo)  # (free engineer slots, launches so far)

    def _load_cursor(self) -> dict:
        path = self.state / CURSOR
        if not path.exists():
            return {}
        try:
            cursor = json.loads(path.read_text())
            if not isinstance(cursor, dict):
                raise ValueError("not a JSON object")
        except ValueError as e:
            raise AgtError(f"unreadable watch cursor {path}: {e}; delete it to start over") from e
        return cursor

    def _save(self) -> None:
        with tempfile.NamedTemporaryFile("w", dir=self.state, suffix=".tmp", delete=False) as f:
            json.dump(self.cursor, f)
        Path(f.name).replace(self.state / CURSOR)
        self.gh.save_etags()

    def _add(self, kind: str, key: str, number: int, data: dict) -> bool:
        if self.queue.add(kind, key, number, data):
            print(f"EVENT {kind} #{number} {data.get('url', '')}".rstrip(), flush=True)
            return True
        return False

    # ------------------------------------------------------------------ poll

    def poll(self) -> None:
        now = _iso(self._clock())
        if "issues" in self.cursor:
            since = quote(self.cursor["issues"])
            path = f"/repos/{self.repo}/issues?state=all&sort=updated&direction=asc&since={since}"
            first = False
        else:
            path = f"/repos/{self.repo}/issues?state=open"
            first = True
        items = self.gh.paginate(path)
        needs_owner = set(self.cursor.get("needs_owner", []))
        for item in items:
            self._issue(item, needs_owner)
        self.cursor["issues"] = max(
            [i["updated_at"] for i in items] + [self.cursor.get("issues", now)]
        )
        if first:
            self.cursor["comments"] = now
        else:
            self._comments(needs_owner)
        self.cursor["needs_owner"] = sorted(needs_owner)
        self.cursor.setdefault("reviews_from", now)  # also for a cursor saved before PR events
        heads: dict[str, str] = {}
        for pr in self.gh.paginate(f"/repos/{self.repo}/pulls?state=open"):
            self._pull(pr)
            self._head(pr, heads)
        self.cursor["heads"] = heads  # only after every move is handled: a failure retries
        self._capacity()
        if self.watch_base:
            self._base()
        self._save()

    def _base(self) -> None:
        """main-red when the default branch's head has a failed check, main-green after."""
        base = self.gh.get(f"/repos/{self.repo}")["default_branch"]
        sha = self.gh.get(f"/repos/{self.repo}/commits/{base}")["sha"]
        runs = self.gh.get(f"/repos/{self.repo}/commits/{sha}/check-runs?per_page=100")
        runs = runs["check_runs"]
        if not runs or any(r["status"] != "completed" for r in runs):
            return  # not finished: decided at a later poll
        failed = handoff.failed(runs)
        url = f"https://github.com/{self.repo}/commit/{sha}"
        if failed and "base_red" not in self.cursor:
            self.cursor["base_red"] = sha
            self._add("main-red", f"main-red:{sha}", 0, {"sha": sha, "url": url, "failed": failed})
        elif not failed and "base_red" in self.cursor:
            del self.cursor["base_red"]
            self._add("main-green", f"main-green:{sha}", 0, {"sha": sha, "url": url})

    def _capacity(self) -> None:
        free, launched = self.slots()
        if free <= 0:
            return
        ready = [
            i["number"]
            for i in self.gh.paginate(f"/repos/{self.repo}/issues?state=open&labels=ready")
            if "pull_request" not in i and launchable(i)
        ]
        if ready:
            data = {"free": free, "ready": ready}
            self._add("capacity", f"capacity:{launched}", ready[0], data)

    def _owner_removed_label(self, n: int) -> bool:
        """True if the owner, not the lead applying an answer, last removed an escalation label."""
        removals = [
            e
            for e in self.gh.paginate(f"/repos/{self.repo}/issues/{n}/events")
            if e.get("event") == "unlabeled" and e.get("label", {}).get("name") in ESCALATED
        ]
        return bool(removals) and removals[-1]["actor"]["login"] == self.owner

    def _issue(self, item: dict, needs_owner: set[int]) -> None:
        n, labels = item["number"], _labels(item)
        data = {"title": item.get("title", ""), "url": item.get("html_url", "")}
        stamp = f"{n}:{item['updated_at']}"
        if item["state"] != "open":
            needs_owner.discard(n)
            if "pull_request" in item:
                merged = bool(item["pull_request"].get("merged_at"))
                if self._add("pr-closed", f"pr-closed:{n}", n, {**data, "merged": merged}):
                    self.closed(n)
            return
        if ESCALATED & set(labels):
            needs_owner.add(n)
        elif n in needs_owner:
            needs_owner.discard(n)
            if self._owner_removed_label(n):
                self._add("owner-answered", f"owner-answered:{stamp}", n, data)
        if "pull_request" in item:
            return
        if "needs-triage" in labels:
            self._add("needs-triage", f"needs-triage:{stamp}", n, data)
        if "ready" in labels and not any(x.startswith(CLAIM_PREFIX) for x in labels):
            self._add("ready", f"ready:{stamp}", n, data)

    def _pull(self, pr: dict) -> None:
        n, sha = pr["number"], pr["head"]["sha"]
        data = {"title": pr.get("title", ""), "url": pr.get("html_url", ""), "sha": sha}
        reviews = [
            r
            for r in self.gh.paginate(f"/repos/{self.repo}/pulls/{n}/reviews")
            if r["state"] != "PENDING"
        ]
        for r in reviews:
            author = r["user"]["login"]
            if author == self.engineer or r["submitted_at"] < self.cursor["reviews_from"]:
                continue
            review = {"url": r["html_url"], "author": author, "state": r["state"].lower()}
            if author != self.owner:
                self._add("review", f"review:{r['id']}", n, {**review, "sha": r["commit_id"]})
            elif r["state"] != "APPROVED" or (r.get("body") or "").strip():
                self._add("owner-feedback", f"owner-feedback:review:{r['id']}", n, review)
        reviewed = any(
            r["user"]["login"] == self.reviewer and r["commit_id"] == sha for r in reviews
        )
        if not pr["draft"] and not reviewed:
            self._add("review-needed", f"review-needed:{n}:{sha}", n, data)
        # The list of open PRs leaves out mergeable; only the PR itself has it.
        if not pr["draft"] and self.gh.get(f"/repos/{self.repo}/pulls/{n}")["mergeable"] is False:
            self._add("pr-conflict", f"pr-conflict:{n}:{sha}", n, data)
        runs = self.gh.get(f"/repos/{self.repo}/commits/{sha}/check-runs?per_page=100")
        runs = runs["check_runs"]
        if runs and all(c["status"] == "completed" for c in runs):
            checks = {c["name"]: c["conclusion"] for c in runs}
            self._add("checks-done", f"checks-done:{n}:{sha}", n, {**data, "checks": checks})

    def _head(self, pr: dict, heads: dict[str, str]) -> None:
        """Hide handoffs for an older head once a PR's head moves (not at first sight)."""
        n, sha = str(pr["number"]), pr["head"]["sha"]
        seen = self.cursor.get("heads", {}).get(n)
        if seen is not None and seen != sha:
            handoff.hide_outdated(self.gh, self.repo, pr["number"], sha, self.lead)
        heads[n] = sha

    def _comments(self, needs_owner: set[int]) -> None:
        since = quote(self.cursor["comments"])
        path = f"/repos/{self.repo}/issues/comments?sort=updated&direction=asc&since={since}"
        comments = self.gh.paginate(path)
        for c in comments:
            n = int(c["issue_url"].rsplit("/", 1)[1])
            login = c["user"]["login"]
            data = {"url": c["html_url"], "author": login}
            if login == self.engineer and c["body"].lstrip().startswith(TO_LEAD):
                self._add("to-lead", f"to-lead:{c['id']}", n, data)
            elif login == self.owner and n in needs_owner:
                self._add("owner-answered", f"owner-answered:comment:{c['id']}", n, data)
            elif login == self.owner and "/pull/" in c["html_url"]:
                self._add("owner-feedback", f"owner-feedback:comment:{c['id']}", n, data)
        self.cursor["comments"] = max(
            [c["updated_at"] for c in comments] + [self.cursor["comments"]]
        )


def engineer_slots(repo: str, launches: launch.Launches | None = None) -> tuple[int, int]:
    """(engineer slots free, launches so far); no slot is free while paused."""
    launches = launches or launch.Launches(repo)
    if state.paused(repo):
        return 0, len(launches.entries())
    limit = int(config.cfg("team.maxEngineers", "1"))
    return max(0, limit - len(launches.live("engineer"))), len(launches.entries())


def loop(
    watcher: Watcher,
    *,
    interval: float,
    keep: float,
    renew: Callable[[], None],
    after_poll: Callable[[], None],
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> None:
    """Poll forever, then run `after_poll` (wake the lead). A failed poll is reported and
    tried again at the next interval."""
    pruned = clock()
    while True:
        try:
            renew()
            watcher.poll()
        except github.GitHubError as e:
            print(f"poll failed: {e}; retrying in {interval:g}s", flush=True)
        after_poll()
        if clock() - pruned >= PRUNE_EVERY:
            watcher.queue.prune(keep)
            pruned = clock()
        sleep(interval)


def _no_lead() -> None:
    """With --no-lead, events stay queued for a lead started by hand."""


def _positive(key: str, default: str) -> float:
    value = config.cfg(key, default)
    try:
        number = float(value)
    except ValueError:
        number = 0.0
    if not number > 0:
        raise AgtError(f".agentconfig {key} must be a positive number, not {value!r}")
    return number


def settings() -> tuple[float, float]:
    """(poll interval, how long handled events are kept), in seconds, from .agentconfig."""
    return _positive("watch.interval", "60"), _positive("watch.keepDays", "7") * DAY


def main(argv: list[str], prog: str = "agt watch") -> int:
    parser = argparse.ArgumentParser(prog=prog, description=__doc__.splitlines()[0])
    parser.add_argument("--repo", help="owner/name (default: the origin remote's repo)")
    parser.add_argument("--once", action="store_true", help="poll once and exit (no lead)")
    parser.add_argument("--no-lead", action="store_true", help="queue events; don't wake the lead")
    args = parser.parse_args(argv)
    repo = args.repo or gitutil.github_repo()
    interval, keep = settings()
    lead = apps.identity("lead", repo)
    gh = github.GitHub(lead.token, etag_file=state.repo_dir(repo) / ETAGS)
    expires = [datetime.fromisoformat(lead.expires_at)]

    def renew() -> None:
        if datetime.now(UTC) >= expires[0] - RENEW_BEFORE:
            fresh = apps.identity("lead", repo)
            gh.set_token(fresh.token)
            expires[0] = datetime.fromisoformat(fresh.expires_at)

    bots = {role: apps.bot_login(role) for role in ("engineer", "reviewer")}
    bots["lead"] = lead.login
    here = not args.repo or args.repo == gitutil.github_repo()  # review worktrees are local
    cleanup = launch.remove_review_worktree if here else (lambda n: None)
    watcher = Watcher(gh, repo, **bots, owner=repo.split("/")[0], closed=cleanup)
    print(
        f"agt watch: {repo} as {lead.login}, every {interval:g}s, keeping handled events "
        f"{keep / DAY:g} days (Ctrl-C to stop)",
        flush=True,
    )
    if args.once:
        watcher.poll()
        return 0
    if not here:
        raise AgtError("run agt watch from the project's checkout: sessions start from it")
    reviver = revive.Reviver(gh, repo)
    wake_lead: Callable[[], None] = _no_lead
    if not args.no_lead:
        wake_lead = wake.LeadRunner(watcher.queue, checkout=gitutil.main_checkout()).tick

    def after_poll() -> None:
        reviver.tick()  # restart sessions that died mid-work
        wake_lead()

    try:
        loop(watcher, interval=interval, keep=keep, renew=renew, after_poll=after_poll)
    except KeyboardInterrupt:
        print("agt watch: stopped", flush=True)
    return 0
