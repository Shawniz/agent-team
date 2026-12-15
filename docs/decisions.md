# Decisions and VERIFY log

Newest first. Each entry: date, decision or VERIFY result, and why.

## A merge-only escalation; capacity counts only launchable issues

Sandbox run on 0.1.12, gaps 29 and 30 (`docs/dry-runs.md`).
- Gap 29: the lead escalated PR #45 only for the merge (a tool bug held its handoff), but
  `needs-owner` also stopped the reviewer from reviewing the PR's conflict update. Now
  `agt escalate --merge-only` adds `needs-owner-merge`: `agt launch` allows it, `agt handoff`
  refuses a PR with either label, and `agt watch` reports the owner's answer to either.
  Not chosen: a launch that ignores `needs-owner` on update reviews (the same label would
  then mean two things).
- Gap 30: `capacity` listed every unclaimed `ready` issue, including ones `agt launch`
  refuses, so a blocked issue woke the lead each time a slot freed. It now leaves out
  `needs-owner` and issues with an open blocker (`issue_dependencies_summary.blocked_by`,
  which counts open blockers only, as `agt launch` reads it).

## A handoff for an older head is hidden as outdated

A handoff stayed on the PR after its head moved, looking current: PR #44 was merged on a
head never handed off. Now, when `agt watch` sees a PR's head move (per-PR heads in its
cursor; updated only after the move is handled, so a failure retries), it hides the lead's
handoffs for other SHAs: GraphQL `minimizeComment` with classifier OUTDATED, then an edit
that puts **Outdated:** (old and new SHA) at the top and renames the marker, so the comment
no longer counts as a handoff and isn't hidden twice. `agt handoff` does the same for the
PR's other handoffs whenever it runs on a ready PR, which covers a head first seen by a
fresh watcher. The handoff text now names its head SHA. Watch and handoff both act as the
lead's bot, the author of the handoffs; comments by others with the marker are left alone.
Not chosen: only in `agt handoff` (misses #44, where no new handoff came before the merge);
deleting the old handoff (loses the record). VERIFY on the sandbox: that the lead App's
installation token (Pull requests: write) may call `minimizeComment` on its own comment,
and may edit it (PATCH issues/comments), and that GitHub shows it collapsed as outdated.

## Engineers put `Closes #N` first and check it before CI

In a sandbox run, 3 of 4 engineer PRs opened without `Closes #<N>`: work-issue gave it only as a
parenthetical before the section list, which engineers followed. `pr-checks / pr-issue` caught
each one and the lead sent it back. Now `Closes #<N>` is the body's first line, and the engineer
runs `agt pr-issue <PR>` right after opening and fixes the body before waiting for CI.

## The reviewer's launch fetches the base, not `agt pr-update`

In a live run `agt pr-update` failed inside Codex's workspace-write sandbox: a worktree's git
data lives in the main checkout's `.git/worktrees/<name>/`, outside the writable area, so
`git fetch` couldn't write `FETCH_HEAD`, and reviewers cloned the repo into /tmp instead.
`agt launch reviewer`, which runs outside the sandbox, now fetches the PR's base with its head,
and `agt pr-update` uses `origin/<base>` as it is. Not chosen: widening the sandbox's writable
roots to the main checkout's `.git` (lets the reviewer rewrite any ref or worktree).

## A red base branch: fix first, hold handoffs

Changes that each pass CI and merge cleanly can still break the default branch together;
more engineers make it likelier. `agt watch` raises `main-red` when a check finishes failing
on the default branch's head (once per red spell, kept in the cursor) and `main-green` when it
passes again. The lead files the fix through draft-issue and starts it before other ready
work. `agt handoff` refuses while the base is red (checks that finished failing on it), so the
owner never merges onto a broken base, and the lead hands off what waited on `main-green`.
Not chosen: requiring branches up to date before merge (every merge makes the other open PRs
stale: an update, checks and a re-review each), and a merge queue (VERIFY whether GitHub's is
available for a repo owned by a personal account). Needs the project's CI to run on pushes to
the default branch.

## Dependent issues wait, through GitHub's blocked-by

With several engineers, a slot frees as soon as a PR opens, so a split's "after #A" part
could start while #A was unmerged; nothing enforced the dependency. draft-issue now records
it as GitHub's own issue dependency (blocked-by, visible in the UI; the lead bot can write it,
checked on the sandbox), and `agt launch` refuses new work on an issue with open blockers
(BLOCKED, not claimed). It reads `issue_dependencies_summary.blocked_by` (open blockers only)
from the issue it already fetches, so an unblocked launch costs no extra request. Restarts
of work already begun aren't held back. Not chosen: a text marker in the issue body (not
shown by GitHub, and parsed by hand). Also: with several to start, the lead prefers issues
whose Evidence files don't overlap work in progress, but never waits on it.

## Free engineer slots are filled without waiting for a merge

An engineer session ends as its PR opens, freeing a slot, but the lead only went back to the
ready issues on `pr-closed` or `resumed`; a launch refused at `team.maxEngineers` was dropped.
With several engineers, ready work would sit until the owner merged something. `agt watch`
now raises `capacity` when a slot is free (fewer live engineer sessions than the limit, not
paused) and unclaimed ready issues exist, once per launch-log length, so once until the next
launch. The lead fills it as on `pr-closed`. Not chosen: queueing refused launches to start
automatically, which would bypass the lead's choice of which issue next (overlap, blockers).
## Re-review of a conflict update

Follows "Merge conflicts go back to the PR's engineer". `agt pr-update` decides, by script,
whether a new head only merges the base in since the last approval: a first-parent walk of
merges whose other parents are all in the base. If so the reviewer checks only the
resolution (`git show --remerge-diff`, git 2.36+), keeps the approved round, and marks the
verdict `update of <sha>`; the handoff doesn't count it as a round. After changes were
requested, or with any other commit, it's a full review. The approval is still a fresh one
on the new SHA, as the ruleset requires.
## Merge conflicts go back to the PR's engineer

For several engineers at once (the owner's aim: up to ~10). Overlapping files are normal in a
team; the cost to keep low is who resolves a conflict and how much review it costs.
- **Detect:** `agt watch` raises `pr-conflict` when GitHub says an open, non-draft PR can't
  merge (`mergeable: false`), once per head SHA. Only `GET /pulls/<n>` carries `mergeable`
  (the list doesn't); ETag makes an unchanged PR free. GitHub computes it after the base
  moves, so it can take a poll or two.
- **Resolve:** the lead sends it to the PR's engineer (`agt launch engineer <N> update`).
  The engineer merges the base in, never rebases: no force-push, and the merge commit lets
  the reviewer see exactly how each conflict was resolved (`git show --remerge-diff`, git
  2.36+). Changes that can't both hold go to the lead, not a side picked silently.
- **Not chosen:** requiring branches to be up to date before merge. With N open PRs, every
  merge makes the other N-1 stale, each needing an update, checks and a re-review. Changes
  that merge cleanly but break together are left to CI on the base (a later step), or a
  merge queue.
- Next: the reviewer reviews only the resolution of an update and it doesn't use a round.

## Skills locate agent-team with `realpath`, never by searching

Gap 2 (the macOS "access data from other apps" prompt). Verified from the sessions'
transcripts: the lead ran `find ~` for `team/roles/lead.md` and `tools/agt/templates/issue.md`,
which the skills name only as "in agent-team"; `find ~` walks `~/Library/Containers`. Each
skill now says agent-team is `realpath <skill folder>/../../..`: Claude reports the skill
folder as the link (`~/.claude/skills/<name>`), so a plain relative path would land in `~`;
`realpath` follows the link to the release checkout (or the `--source` one). Not chosen: an
`agt` command printing the path (`agt install` doesn't record `--source`), or an `agt guard`
rule refusing `find ~` (treats the symptom; can come later if searches recur).

## `agt doctor` rulesets as a bot

Gap 22 (`docs/dry-runs.md`, #34 run). Verified on the sandbox: the rulesets API leaves
`bypass_actors` out for a token without repo admin (the bots); the owner's token gets `[]`.
Doctor compared the missing field and printed `differs`. Fix (#60): compare bypass actors
only when present, and say when they weren't visible, rather than fail every bot's doctor run
or give the bots admin.

## Skills from the release; project files updated through a PR

Gaps 17 and 18 (`docs/dry-runs.md`).
- Gap 17: agt came from a release tag, but the skills were linked from the development
  checkout, so switching its branch changed live sessions (the lead triaged #32 while it was
  on an unmerged branch). `agt install` now keeps its own checkout of agent-team at
  `$XDG_DATA_HOME/agt/agent-team`, detached at `v<installed version>`, and links the skills
  from it; links into another checkout are moved, real folders still never overwritten.
  `--source` keeps the old behaviour for developing skills. `agt doctor` reports skills that
  don't match the installed agt. Packaging the skills inside the wheel was the other option:
  the package is built from `tools/`, so it would need files from outside its tree (not
  tried with `uv_build`), or the skills moved, breaking the repo layout (SPEC 3).
- Gap 18: `agt setup` commits files straight to the default branch, which its own ruleset
  rejects ("changes must be made through a pull request"). A direct PR from setup would fail
  `pr-issue` and need a review anyway. So a blocked file is reported (exit 1, the other steps
  still run), and `agt setup --files` writes the files into the current checkout: the update
  is an ordinary issue built by an engineer, reviewed and merged by the owner.

## A shorter issue: the core always, the rest only when it says something

Dry run 1, gap 1 (`docs/dry-runs.md`), as agreed with the owner: length follows the problem,
and the reviewer must not be primed. The Bug form and issue-lint disagreed (a form filled as
given couldn't reach `ready`), and the lead's rewrites were long, with Evidence naming the
cause and the fix.
- issue-lint requires Problem, Acceptance criteria and a size; for bugs also Steps to
  reproduce, Expected and Actual. The size is one line, `Size: ~N lines` (a `Size estimate`
  heading still works; `agt routine` reads either through `parse_sections`).
- Out of scope, Open questions, Evidence and Notes are optional; empty ones (an unfilled form
  field) are ignored. Assumptions and Related become Notes (old headings still map there).
  Open questions still gate `ready`; Evidence, when present, still needs a source.
- The forms ask only for the core (bug: Problem, Steps, Expected, Actual; feature: Problem),
  plus optional Notes; the lead adds criteria and the size in triage.
- draft-issue: Evidence is symptoms and sources, never cause or fix; no "None" sections.
  Whether a body diagnoses can't be linted: it is the skill's rule.
- This changes the legacy issue-lint contract on purpose; its tests were updated with it.

## run-checks --test for test-first

Dry run 1, gap 4 (`docs/dry-runs.md`): `run-checks` only ran the full suite, so to watch a new
test fail the engineer called `uv run pytest` directly, against the rule that checks run
only through `run-checks`. The rule stays (skills stay stack-neutral; no invented commands);
the project now names its test runner once: optional `check.test`, run by `run-checks --test
<args>` with the args appended, shell-quoted. Only `--test` takes arguments. The full
`run-checks` still decides green. Without `check.test`, `--test` errors and work-issue falls
back to the full suite.
## Review worktrees removed on close; engineers wait for CI at 30s

Dry run 1 gap 3 and dry run 2 gap 10 (`docs/dry-runs.md`).
- Gap 3: review worktrees (`<main>-review-<N>`) piled up; only engineers remove theirs
  (`wt-done`). The reviewer can't remove its own folder, and the lead would have to know the
  path, so `agt watch` removes it when it first sees the PR closed (`git worktree remove`,
  never forced: one with changes is kept and reported). Only from the project's checkout.
- Gap 10: the engineer waited for CI with `--interval 300`, idling up to 5 minutes after CI
  finished while holding the only engineer slot. Exiting after the push and relaunching on
  `checks-done` was the other option; rejected because a CI failure is best fixed in the
  session that wrote the code, and `run-checks` matching CI makes failures rare. The
  interval is now 30s; the session holds its slot only while CI runs.

## Review rounds past the limit; one reviewer per head SHA

Gap 8 (dry run 2) and gap 16 (gaps 14-15 re-test), `docs/dry-runs.md`.
- Gap 8: after the lead's ruling, every revision got a full review and each new finding was
  upheld, so the work grew without bound. Past `team.reviewRounds`, a finding blocks only if
  the ruled or requested change is missing or wrong, or the revision breaks what worked; the
  rest are suggestions, which the handoff lists for the owner (gap 14). The lead weighs scope
  as well as correctness: a real finding outside the issue becomes a new issue. Owner
  feedback still counts as a round: with this rule, the reviewer still checks the owner's
  change but can't widen it, so no separate count was added. The verdict's "round 3 of 2"
  stays: it is how the reviewer knows it is past the limit.
- Gap 16: `review-needed` and `checks-done` for one SHA arrived in separate lead runs and the
  lead launched the reviewer for both; the second was queued and started after the verdict.
  `agt launch reviewer` now reads the PR first and says NOT NEEDED (exit 0, so a queued launch
  is dropped without waking the lead) when the head SHA has a verdict or a live reviewer on
  it. A queued launch is re-checked the same way when it starts, which covers the stale
  queued launch deferred earlier for reviewers. `--again` keeps the lead's overrule path,
  which re-reviews the same SHA. Stale queued engineer launches: still not seen; not done.

## Dry run scenario 3 coverage

Run 3 (`docs/dry-runs.md`) produced no dispute: the review approved in round 1 with one
suggestion. Run 2's review deadlock and the lead's ruling are the evidence for the lead's side
of scenario 3. VERIFY: an engineer disputing a blocking finding through `agt ask-lead`, and the
lead ruling on it, hasn't happened in a run. Not forced: a planted dispute would test the
setup, not the team. Check it on the first real one.

## Open suggestions in the handoff; owner feedback on a PR wakes the lead

Dry run 3, gaps 14 and 15 (`docs/dry-runs.md`). After an approval nobody acts on the
reviewer's suggestions, and the handoff only counted them. The owner replied "do this" on
one; the watcher ignored it (owner comments counted only on `needs-owner` items).
- `agt handoff` lists the suggestions made on the handed-off SHA, with links; earlier rounds'
  were answered in pr-feedback. Read from the `**suggestion:**` prefix review-pr sets.
- New watcher event `owner-feedback`: the owner's comment on a PR (outside `needs-owner`) or
  review on one. A review-thread reply is a review on GitHub (state commented), so no extra
  endpoint is polled; a bare approval is skipped. The lead sends it to the engineer in
  pr-feedback mode, where the owner's asks count as blocking. Owner comments on plain issues
  still wake no one: not seen in a run.

## Only the owner's own label removal is an answer; handoff wording

Dry run 2 re-run, gaps 12 and 13 (`docs/dry-runs.md`).
- Gap 13: the lead removes `needs-owner` when it applies an owner's comment (gap 7), and the
  watcher read that removal as a second answer; through gap 9's queue it started an unneeded
  engineer session after the handoff. When the label disappears, the watcher now reads the
  issue's events and counts it only if the owner removed it (one extra request, only then).
  Not done: dropping a queued launch whose item moved on. With the duplicate event gone, the
  only way to queue a stale launch is a redundant relaunch by the lead; revisit if a run shows
  one.
- Gap 12: the handoff's last line read "Still needs your judgement", but since gap 7 it only
  restates answered escalations. It now reads "Owner decisions (answered)".

## Engineers ask the lead through agt ask-lead

Dry run 2 re-run, gap 11 (`docs/dry-runs.md`): the watcher wakes the lead only for an
engineer comment starting with `**To the lead**` (phase 6 decision), but work-issue only said
"a comment addressed to the lead". The engineer posted its plan as `**Plan for lead
approval**`, the lead never woke, and the run stalled.
- The marker is a mechanic, so it lives in `agt` (handbook: deterministic over prose; skills
  call agt commands). `agt ask-lead` posts the comment with the marker, taken from
  `agt.watch.TO_LEAD` so the two can't drift; work-issue and the engineer role call it.

## A launch refused for a running session is queued

Dry run 2, gap 9 (`docs/dry-runs.md`): the lead's `agt launch engineer 22 pr-feedback` was
refused because the previous engineer session was still waiting on CI. When it exited,
nothing retried, and the run stalled with a blocking review and nobody on it.
- Only that refusal is queued (`<state>/waiting.json`, latest request per issue or PR wins):
  the others (paused, `needs-owner`, not ready, limits) are decisions or have their own
  pickup.
- The watcher's reviver starts a queued launch once no session for its issue or PR is live.
  A refusal or failure then goes to the lead as `session-died` with the reason, so the lead
  skill needs no new section; a GitHub error keeps it queued for the next poll.

## Escalated work waits for the owner

Dry run 2, gap 7 (`docs/dry-runs.md`): the lead noticed the migration met escalation test 1
after the build had started, and routed it to the handoff instead of escalating. The owner
would have been asked only after the design was spent, with nothing tracking the question.
- The lead escalates a decision that meets a test as soon as it is open, on the item the work
  waits on (the issue until a PR exists, then the PR). The handoff's `--owner-decision` only
  restates an answered escalation.
- The hold is mechanical (handbook: deterministic over prose): `agt launch` refuses an
  engineer for an issue, and a reviewer for a PR, labelled `needs-owner`.
- On the owner's answer the lead removes `needs-owner` if the owner only commented, then
  resumes. The removal makes the watcher send a second `owner-answered`; the lead finds it
  already applied. Accepted rather than adding state to the watcher.

## Protected paths: one rule for who approves

Dry run 2, gap 6 (`docs/dry-runs.md`): `agt protected` and the `.agentconfig` template said a
protected path "needs the lead's approval", while `team/roles/lead.md` sends migrations to the
owner. The lead followed the first and approved a migration in triage.
- The rule lives in `team/roles/` only: a protected path makes the work non-routine, so its
  plan goes to the lead, who approves it or escalates it by the escalation tests. The tool
  docstring and the template now point there instead of naming an approver.
- The issue is not where plans are approved. draft-issue never records an approval; work-issue
  sends the plan even if the issue claims one.
- Projects keep their own `.agentconfig` (`agt setup` leaves it as is), so the sandbox's copy
  still has the old comment until edited there.

## Phase 6 done: the watcher catches up after a sleep; a claim stops a double pickup

Live on the sandbox, with `agt watch --no-lead` (no paid sessions):
- **Simulated sleep:** the running watcher was frozen with SIGSTOP (as a sleeping laptop
  freezes it). Meanwhile: a `needs-triage` issue (#15), an engineer `**To the lead**`
  comment (#16), a scratch PR (#17) with its checks finished and a reviewer-bot review.
  After SIGCONT the first poll queued each change once (`needs-triage` #15, `to-lead` #16,
  `review` #17, `checks-done` #17); no `review-needed`, rightly, since its head was
  reviewed. The next poll added nothing.
- **Restart:** with the watcher stopped, #15 moved to `needs-owner` and the owner answered,
  and PR #17 was closed. A fresh watcher queued `owner-answered` #15 and `pr-closed` #17
  from its saved cursor; a second run, nothing.
- **Double pickup:** 5 rounds of two concurrent `agt claim` on #16: one claim each time.
  `agt launch engineer 16` with the issue `ready` but held by another engineer was refused
  (exit 1) before anything started; `launches.log` stayed empty.
- Scratch issues #15 #16 and PR #17 closed, branch deleted.
- Still to run with agent sessions (phase 8's dry runs): the lead, engineers and reviewer
  themselves. They need release 0.1.2 installed and `agt install` (skills).

## Sessions that died mid-work are restarted

- "Died mid-work": for the latest launch of an issue or PR, the process is gone, its log has
  no successful end, and (engineer) its worktree still exists. A process that's gone isn't
  enough: work-issue ends on purpose when it asks the lead a question, leaving its worktree
  and claim. Claude's `--output-format json` ends with `{"type": "result", ...,
  "is_error": false}` (checked on a real run); Codex now writes its last message to
  `<log>.last` (`--output-last-message`), which exists only once it completes.
- `agt watch` checks after every poll, so after a sleep or reboot too: an engineer is
  resumed (`agt launch engineer <N> resume`), a reviewer restarted. Restarts are marked
  `auto` in `launches.log`; after 2 in a row, or a restart that is refused or fails, a
  `session-died` event goes to the lead (new lead skill section 10), once per launch, and
  the watcher stops trying. A GitHub error (no network yet after waking) is retried next
  poll instead. Nothing is restarted while paused.
- VERIFY still open: whether Codex writes `--output-last-message` when a run fails. If it
  does, a failed review counts as finished and isn't restarted; the PR then still lacks a
  review, which the lead sees.

## agt launch reviewer (Codex)

- VERIFY (codex-cli 0.172.0): `codex exec --sandbox workspace-write -c
  sandbox_workspace_write.network_access=true "$<skill> <args>"` runs a skill headless
  (skill from the project's `.agents/skills`; 22 s). In that sandbox `agt as reviewer --
  gh api ...` worked (keychain and network reachable), and `touch ~/x` was refused by the
  OS ("Operation not permitted"). The temp folders (`/tmp`, `$TMPDIR`) stay writable.
- So for Codex the sandbox enforces "no deletes outside the session's folder" itself;
  `agt guard` (a Claude Code hook) covers Claude sessions only.
- VERIFY: Codex's commands don't see the session's `gh` stand-in or `GIT_CONFIG_*` (it runs
  a login shell, which rebuilds PATH, and drops variables named like `*KEY*`/`*TOKEN*`).
  They still have no personal access: plain `gh` isn't logged in and `git push` can't
  authenticate. review-pr already runs every GitHub command as `agt as reviewer -- ...`,
  which is what works there.
- The reviewer works in a detached worktree at the PR's head SHA (`<main>-review-<N>`,
  fetched from `pull/<N>/head`), moved to the new head on a re-review, so it can read the
  code around the diff. One reviewer per PR at a time; refused while paused or for a
  closed PR. `launches.log` records the SHA and the program, so liveness checks `codex`.
- Not yet live end to end: the team's skills aren't installed on this laptop (no
  `lead`/`work-issue`/`review-pr` in `~/.claude/skills` or `~/.agents/skills`); `agt
  install` comes with the phase's live check.

## agt launch engineer

- New work needs `ready` (SPEC 7.4). Launch picks the lowest free name `eng-1`, `eng-2`, ...
  (free: no live session has it), claims the issue, creates `issue-<N>-<slug>` from the
  base branch in a worktree where `wt` would put it, and starts `claude -p "/work-issue <N>"`
  in its own process group, so it outlives the lead that launched it. The prompt names the
  engineer (work-issue's ENGINEER).
- `resume` and `pr-feedback` restart the issue's one claimed engineer in its branch,
  reusing its worktree or recreating it from the local or remote branch.
- If anything fails after a new claim (the worktree, the bot identity, starting Claude), the
  claim is released before the error is reported: otherwise the issue would stay claimed
  with no session working on it, and nothing would notice.
- Refused (exit 1, nothing changed): paused; `team.maxEngineers` live engineer sessions
  (default 1); the issue's session already running; not `ready`; the claim refused. A live
  session is a pid from `launches.log` that is still a `claude` process.
- **Commits are the engineer bot's.** The lead runs `agt as lead -- agt launch ...`, so
  without care the session would inherit the lead bot as git author, or fall back to the
  owner's git identity. Sessions drop inherited author settings, and launch sets the
  engineer bot's (one `agt.apps.identity` call per launch).
- Not yet live: a real engineer run is the phase's live check, with an `agt` release
  that has these commands installed (sessions run the installed `agt`).

## The watcher wakes the lead

- After each poll, with events pending and no lead running, `agt watch` starts
  `claude -p "/lead <the pending events as JSON>"` in the project's main checkout. The
  events are the lead's work list (lead skill, section 1), so the skill needs no `agt
  events` step: the watcher acks exactly the events it passed once the session ends with
  exit 0 and `is_error: false`. Events arriving meanwhile start the next session.
- One lead at a time. A failed session keeps its events and the next try waits 10 min,
  doubling to at most 4 h, so a broken setup doesn't start a paid session every minute.
  Each run's JSON result is in `<state>/lead/<time>.json`.
- Sessions (agt.session, shared with the launcher): auto mode, `agt guard` as a hook via
  `--settings`, `AGT_GUARD_ROOT` = the checkout, and no personal GitHub access: GitHub tokens
  removed, `GH_CONFIG_DIR` an empty folder, git's github.com credential helpers cleared.
- **A `gh` stand-in** first on each session's PATH runs the real gh through `agt as
  <role>` (directly when `agt as` already set GH_TOKEN). The skills run their reads as plain
  `gh` (lead: `gh issue list`; work-issue: `gh issue view`), which would otherwise fail
  without a login; now every gh call acts as the session's bot, with no rule to remember.
  Live: plain `gh issue list` in a lead session ran as `agt-team-lead[bot]`; `gh api user`
  got 403 (an App token can't read a user), so it wasn't the owner.
- VERIFY live: a headless session in that environment got "not logged into any GitHub
  hosts" from `gh`, and `git push` couldn't authenticate; `agt as lead -- gh api ...` and
  `agt as lead -- git ls-remote` in the same environment worked as the lead's bot.
- Events queued in the same second are now ordered by a nanosecond stamp (`queued_ns`);
  before, they came out in id order.
- A full lead run on the sandbox waits for the launcher (`agt launch`), which the lead
  calls; it is part of the phase's live check.

## Work skipped for a limit or a pause is picked up again

- The lead skill said a refused item "comes back with the next event", but the queue
  reports each change once, so a `ready` issue skipped while the one engineer was busy was
  never offered again. And no event told the lead a PR had merged, which is when it
  releases the claim (and the engineer slot frees).
- Now: the watcher queues `pr-closed` (once per PR, with `merged`), and `agt resume`
  queues `resumed`. For both, the lead skill's new section 9 releases the claim (for a PR),
  then delegates the oldest unclaimed `ready` issues as far as the limits allow. Capacity
  only frees on those two events, so nothing waits for an event that never comes.

## Headless sessions; agt guard

- VERIFY (Claude Code 2.1.337): `claude -p "/<skill> <args>" --permission-mode auto` runs a
  skill headless with its arguments, and auto mode runs its Bash commands without a prompt
  (scratch skill: 2 turns, 9 s, $0.09, `--output-format json --no-session-persistence
  --max-budget-usd`). `-p` skips the workspace trust dialog.
- **`agt guard`**, the fixed rule under auto mode (owner: "I just don't want rm -rf
  situations"): a PreToolUse hook on Bash. It refuses `rm` with `-r`/`-R`/`--recursive`,
  `find` with `-delete` or `-exec rm`, and `git clean` unless every target resolves inside
  the session's root (`AGT_GUARD_ROOT`, set by `agt launch`, else the git top level). Also
  refused: the root itself (except `git clean`, `find` and globs, which delete its
  contents), targets with `$`/backticks, `xargs` into a recursive delete, and a delete after
  a `cd` in the same command. `sudo`/`env` prefixes and `sh -c '...'` are looked through.
- **Fails closed:** exit 2 refuses; an unreadable payload or command is refused, and guard
  skips the pin check, since a hook that errors (exit 1) lets the command through.
- VERIFY live: a headless session with the hook (`--settings`) ran `rm -rf build` inside
  its folder and was refused `rm -rf <outside folder>`, with the reason passed to Claude;
  the outside folder survived.
- Not a sandbox: it reads the command text. Deletes hidden in a script the agent writes and
  runs are left to auto mode.
## agt watch: pull requests (phase 6, second half)

- Open PRs are read in full each poll (one list, plus reviews and check runs per PR); with
  ETags an unchanged PR costs nothing.
- `review-needed` (key: PR + head SHA): an open, non-draft PR with no submitted review by
  the reviewer bot on its head SHA. A push is the re-review request.
- `review` (key: review id): any submitted review since the watcher's first run, except the
  engineer bot's (replying in a review thread creates a "commented" review). Reviews older
  than that start are not replayed; a cursor saved before this change starts it at the
  next poll.
- `checks-done` (key: PR + head SHA): every check run on the head SHA has completed, with
  each run's conclusion. Check runs, not check suites: GitHub can leave a suite queued for
  an App that never runs. A workflow that starts after all others finished can come after
  this event; the handoff reads the required checks itself (SPEC 8).
- Live on the sandbox (scratch PR #12, closed, branch deleted): `review-needed` on opening,
  `checks-done` once pr-checks finished, `review` for the reviewer bot's review; a re-poll
  added none. The same run found the missing-cutoff crash above, now tested.

## agt watch: issues and comments (phase 6, first half)

- Polls as the lead's bot, renewing its token 10 min before it expires. A failed poll is
  printed and retried at the next interval, so a laptop waking without network carries on.
- **Catch-up:** the first run looks at open issues only (no replay of history) and starts
  comments from now. Later polls ask for issues and comments updated since a cursor saved in
  the state folder, taken from GitHub's own `updated_at` (no clock drift). The cursor is
  inclusive, so the overlap repeats a change; the queue's dedupe absorbs it.
- **Event keys name a change:** issue events are keyed by number and `updated_at`, comment
  events by comment id. An issue unchanged since it was handled is not reported again.
- `owner-answered`: a comment by the repo owner on an item labelled `needs-owner`, or the
  label removed from an open item (the watcher keeps the set of `needs-owner` items).
  Closing such an item is not an answer.
- Handled events are pruned hourly once older than `watch.keepDays` in `.agentconfig`
  (default 7; owner's decision: a setting, not a constant). Pending events are never pruned.
  `watch.interval` and `watch.keepDays` must be positive numbers, else watch stops with an
  error naming the key.
- Live on the sandbox (scratch issue #10, closed): a `needs-triage` issue became one event; a
  second poll added none. After setup step 6 (scratch issue #11, closed): the engineer bot's
  `**To the lead**` comment became one `to-lead` event; its other comment and a re-poll none.

## The engineer App gets Issues: write

- VERIFY on the sandbox (scratch issue #10, closed): with Issues read, `agt as engineer -- gh
  issue comment` failed with "Resource not accessible by integration". work-issue sends
  questions for the lead as an issue comment, often before a PR exists (a plan that isn't
  routine, evidence that has drifted), so they had nowhere to go.
- Owner's decision: Issues: write (not a draft PR per question, not a local-only queue).
  Filing or editing issues stays forbidden by the engineer role; the permission is for
  comments. `docs/setup.md` step 6; `agt doctor` checks it.

## Event queue and `agt events`

- One JSON file per event in `<state>/events/`, moved to `events/done/` when the lead acks it.
  Fields: `id`, `kind`, `key`, `repo`, `number`, `at` (UTC), `data`.
- **Dedupe by key, for good:** the id is a hash of a key naming the change, and a key is
  never queued twice, even after its ack. So keys must name a change, not a state: the
  watcher (next PR) puts the head SHA, review id or comment id in them.
- The lead reads `agt events --json` and acks with `agt events --ack <id>...`; this is the
  interface the lead skill (phase 5) uses. Writes are a rename of a finished temp file, so
  the lead never reads half an event while the watcher writes.
- `done/` is never pruned yet; it grows by one small file per change. Pruning waits until
  its size matters.
## Phase 7 done: live escalate and handoff on the sandbox

- Scratch issue Shawniz/agent-team-sandbox#13 (filed by the lead bot), PR #14 (engineer bot),
  approved on its head SHA by the reviewer bot with its `Review of <SHA>:` verdict line;
  both required checks green.
- `agt handoff 14` before the review: NOT READY (no approval, no verdict, checks pending),
  exit 1, nothing posted.
- **The lead App couldn't comment on a PR with Pull requests: read** (403 "Resource not
  accessible by integration" on `POST /issues/14/comments`). Its existing PR replies (lead
  skill sections 4 and 6) had the same gap. Owner's decision: the lead App gets Pull
  requests: write (SPEC 10, `apps.PERMISSIONS`, `docs/setup.md`). Still can't merge or count
  as an approval: Contents stays read.
- After the change, `agt handoff 14` posted the full SPEC 8 summary as `agt-team-lead[bot]`,
  @mentioning the owner; a re-run printed `(already)` and posted nothing.
- `agt escalate 13 ... --test 4` posted the structured comment and added `needs-owner`.
- Phase 7 "done when" met: the owner received a complete handoff on a scratch PR.
- Still VERIFY, moved to phase 6 PR 5 (the watcher wakes a headless lead): the banner from
  a headless session. Both commands here ran from a Claude Code session's shell.

## Phase 7 plan: escalate and handoff

- PRs: (1) `agt escalate`; (2) the handoff summary, gathered and checked; (3) `agt handoff`
  posts it and notifies; (4) live run on the sandbox (done when the owner receives a
  complete handoff). Runs alongside the rest of phase 6; neither depends on the watcher.
- The owner is notified by a macOS banner (owner's choice: they work at the laptop), on top
  of the comment, which @mentions the repo owner. A failed banner is an error after posting,
  not a silent skip.
- `agt handoff` refuses a PR that isn't merge-ready (approval on an older SHA, a required
  check not green): the rule is code, not prose in the lead skill.

## agt handoff: posted once per SHA

- Not merge-ready → `NOT READY` and each problem, exit 1, nothing posted. The lead skill
  routes each problem back to its section.
- The comment's first line is `<!-- agt:handoff <SHA> -->`; a re-run on the same SHA prints
  the earlier comment's link and posts nothing (no second banner). A new SHA (approved and
  green again) gets its own handoff.
- It @mentions the repo owner and covers SPEC 8's list: PR link and title, issues closed,
  verdict line, SHA reviewed, rounds, each required check, the ticked criteria (with their
  covering tests, as work-issue writes them), and `--owner-decision` (default "none").
- Banner title `agt: <repo>#<N> ready to merge`; a failed banner is an error after posting,
  as for escalate.

## Handoff summary: what makes a PR merge-ready

- Approved: the last APPROVED or CHANGES_REQUESTED review on the head SHA is an approval
  (comment-only reviews don't count either way), and the reviewer's latest `Review of <SHA>:`
  verdict comment on that SHA starts `approve,` and doesn't say the approval isn't eligible.
  Rounds are all verdict comments on the PR, as review-pr counts them.
- Required checks are read from the base branch's active rules
  (`GET /repos/{repo}/rules/branches/{base}`), so they match what GitHub enforces. Each is
  looked up in the head SHA's check runs (latest run per name), then in commit statuses.
  `success`, `neutral` and `skipped` pass, as GitHub counts them; no required checks at all
  is a problem, not a pass.
- Acceptance criteria are the checklist under the PR body's "Acceptance criteria" heading or
  bold label (work-issue's PR format); none, or any unticked, is a problem.
- Tried read-only on sandbox PR #8: its rules, check runs and the reviewer bot's approval
  read as expected.

## agt escalate: comment, label, banner

- The comment starts with `<!-- agt:escalation -->` (for the watcher), @mentions the repo
  owner (a personal account, SPEC 2), and gives the decision, numbered options, the
  recommendation and the escalation test met. Then `needs-owner` is added.
- `--test {1-4}` is required, so every escalation names the test that justifies it; the lead
  skill's call gains it. At least two options, none blank: one option is not a decision.
- Comment first, then label: a failure in between leaves an explained comment, not an
  unexplained label. Re-running posts a second comment (escalations aren't deduplicated).
- The banner is `osascript display notification`, with the text passed as arguments so it
  can't run as AppleScript. Verified on the owner's Mac: `osascript` exits 0 but shows nothing
  until Script Editor may notify (owner step, `docs/setup.md`); after that it shows. VERIFY
  on the sandbox run: the banner shows when agt runs from a headless session.

## Per-repo state folder; pause; ETags kept across restarts

- State lives in `$XDG_STATE_HOME/agt/<owner>/<name>/` (default `~/.local/state`), so SPEC
  7's `<repo>` is owner and name as two folders. Created on first use, never committed.
- `agt pause` / `agt resume` set and clear a `paused` file there; both are idempotent and
  per repo. Pausing stops new launches only; running sessions carry on.
- The GitHub client takes an optional `etag_file`: it loads the cache on start and writes it
  back (atomically) when told, so a restarted watcher's first poll is conditional. Only the
  watcher uses it: a cached body is the reply to one identity's token, so the cache isn't
  shared between roles. A corrupt cache is an error naming the file, not silently dropped.
## Phase 5 done: the contradiction sweep

- A read-through of `team/`, fixing where a rule sat in two places or two places disagreed:
  - Lint suppressions: the handbook forbade them, while work-issue and the lead skill let
    the lead allow one. Owner's decision: no exceptions. An engineer who can't pass a check without
    suppressing it sends it to the lead; changing a check is escalation test 4.
    Existing tests are never weakened or edited to make them pass.
  - "Decisions are one-line comments" was in the handbook and the lead role; the role now
    points to the handbook.
  - "Never merges" / "never files issues" were restated in skills; only the roles say it.
  - One pipeline line across the four skills; `issue-lint` sits inside the draft-issue stage
    (draft-issue runs it; it labels the issue `ready`), not as a stage of its own; draft-issue no longer sends READY issues to
    `/work-issue` (the lead delegates) and work-issue resumes through `agt launch`.
- No test over `team/` prose (owner's decision): grepping wording is brittle and proves
  nothing about consistency; the sweep is a review, recorded here.
- Phase 5 "done when" met: no "ask the human" left, each rule in one place.

## Phase 6 plan: watcher, claim lock, launcher

Owner's decisions:
- Launched Claude sessions run in auto mode (`--permission-mode auto`), plus a fixed
  pre-tool hook that refuses recursive deletes outside the session's own worktree. Launched
  sessions get no personal GitHub credentials: GitHub is reached only through `agt as`.
- An engineer's comment for the lead starts with `**To the lead**`; the watcher wakes the lead
  only for such comments by the engineer bot.
- `agt watch` runs in the foreground in a terminal tab; a launchd agent can come later.
- The 1-hour token limit (phase 4) needs no refresh: skills run each GitHub command through
  `agt as <role>`, which mints a token per command.

## agt claim / release: the claim lock

- A claim is the label `in-progress:<engineer>`; `claim` creates the label if missing,
  refuses if another engineer holds the issue, and succeeds without change for the holder.
- **The add's reply is not a lock.** On the sandbox (scratch issue #9, closed), two
  concurrent claims both succeeded in 2 of 5 runs when the check read the labels the add
  returned. Now `claim` waits 3 s, reads the labels again and, if several claims are there,
  the one whose latest `labeled` event has the lowest id wins; the others remove their own.
  Live: 10 of 10 concurrent pairs ended with exactly one claim.
- VERIFY done (SPEC 7.2): an issue can't be assigned to an App's bot user. As the lead App,
  adding assignee `agt-team-engineer[bot]` got 403, and the bot is not an assignable user of
  the repo (404). Labels are the claim.
- Engineer names are lowercase letters, digits and `-`, at most 40, so the label stays valid.
## lead skill: the agt contract phases 6-7 build to

- The lead skill names these commands; phases 6-7 implement them as named:
  - `agt launch engineer <N>` (claim, worktree, `/work-issue <N>`), plus
    `agt launch engineer <N> resume` and `agt launch engineer <N> pr-feedback`, which reuse
    the claimed issue's worktree (`wt-resume`) and pass the mode to work-issue;
  - `agt launch reviewer <PR>`; `agt release <N>`;
  - `agt escalate <N> --decision ... --options ... --recommend ...`; `agt handoff <PR>`.
  `agt launch` refuses while paused or at `team.maxEngineers`; the skill treats a refusal as
  "come back later", not an error.
- The lead runs GitHub writes as `agt as lead`, `agt escalate` / `handoff` / `release`
  included; `agt launch` starts each session under its own role's identity.
- The watcher's events are the lead's work list. Besides SPEC 7.1's list, phase 6 needs:
  engineer comments addressed to the lead (see work-issue above), and PRs merged or closed
  (for `agt release`). A session started by hand builds the list from GitHub instead.
- The reviewer is launched only once a SHA's required checks have finished, so it reviews
  with the CI evidence in. Follow-ups are filed at handoff, when the PR is merge-ready.
- A review deadlock (round limit, or a disputed finding) is decided per finding: upheld →
  engineer `pr-feedback`; overruled → re-review, and review-pr doesn't raise it again. The
  required approval still applies; needing to drop it is escalation test 4.

## review-pr: one review per SHA, rounds counted from verdict lines

- The review is posted with `gh api .../pulls/<PR>/reviews` and an explicit `commit_id`, so
  it is pinned to the SHA reviewed (`gh pr review` can't pin one). The diff is re-checked
  against `headRefOid` before posting; a moved head restarts the review.
- Rounds are counted from the reviewer's own `Review of <SHA>:` verdict comments rather than
  by review author, because the reviewer bot's login depends on the App name the owner chose.
- An `APPROVE` is checked with `reviewDecision`; if it doesn't read `APPROVED`, the verdict
  line says the approval isn't eligible and the verdict is chat-only (SPEC 6.3). If
  `agt as reviewer` fails, the skill posts nothing under another identity.
- VERIFY in phase 8 (dry runs): the review payload with inline `comments` as written in the
  skill, and `reviewDecision` after a reviewer approval on a repo with the review ruleset.

## work-issue: no approval gate for routine work; questions go to the lead

- The gate is `ready` plus this engineer's `in-progress:<engineer>` claim; issue-lint is no
  longer run by the engineer (the workflow owns `ready`). A hand-started session claims with
  `agt claim <N> engineer`, so `engineer` is the default engineer name.
- `agt routine` replaces the approval gate. Not routine → the plan goes to the lead as an issue
  comment and the session ends; the lead's answer resumes it (`/work-issue <N> resume`). The
  old `async` mode is gone: its plan comment is only needed when the lead must approve.
- Reviewer findings: a push (new SHA) is the re-review request, since the watcher starts a
  review on any SHA without one. A disputed blocking finding goes to the lead.
- CI wait: `gh pr checks --required --watch --interval 300` until the watcher can deliver CI
  events to engineers.
- For phase 6: the watcher (SPEC 7.1) must also wake the lead on engineer comments addressed
  to it (plans, drift, disputes), and the launcher must resume the engineer after the lead
  answers. Neither is in 7.1's watch list yet; how a comment is addressed to the lead is
  decided there, and work-issue's "send it to the lead" paragraph changes to match.

## draft-issue: the lead files; only the workflow sets `ready`

- The lead files, amends, splits and closes duplicates without asking (SPEC 4.2), as its own
  bot (`agt as lead`). Draft-only mode remains for when the owner asks for it.
- `ready` has one writer: the issue-lint workflow (`issue-lint --apply`). draft-issue checks
  the label appeared after the run and reports if it didn't, rather than adding it. It still
  applies and removes `needs-info`, which lint leaves alone. Owner's decision.
- Open questions are only for facts the reporter must supply and decisions meeting an
  escalation test; ordinary scope questions are the lead's to decide.

## Phase 3 complete: required checks live on the sandbox

- Released `v0.1.1` on `6ae8297` and moved `v0.1` there; CI's tag check passed and the
  https install from `@v0.1` gave agt 0.1.1.
- With the owner's go-ahead, the sandbox rulesets were disabled for one `agt setup` run, which
  wrote `agt-pr-checks.yml`, added the required checks and re-enabled both rulesets.
- VERIFY done: GitHub stores the required-checks rule as sent (plus
  `do_not_enforce_on_create: false`), so a second `agt setup` run was all `unchanged` and
  `agt doctor` was clean.
- Temporary PR #7 (closed, branch deleted): `gh pr checks --required` listed exactly
  `pr-checks / pr-size` and `pr-checks / pr-issue`. With no issue link, pr-issue was red and
  the PR was BLOCKED; after `Closes #5` all three checks passed and it stayed BLOCKED only on
  the required approving review.

## Required checks in the "agt: review" ruleset

- "agt: review" requires `pr-checks / pr-size` and `pr-checks / pr-issue` (the names verified
  on the sandbox: stub job / called job), accepted only from GitHub Actions (integration id
  15368) so no other App can report them. `pr-checks / protected-paths` is not required.
- The project's own CI checks are required by name from `.agentconfig`
  (`review.requiredCheck`, repeatable), from any source: agt can't know which App reports
  them. Setup reads them from the `.agentconfig` on the default branch, as it does the pin.
- Not "strict" (the branch needn't be up to date with the base): a rebase on every merge would
  cost a review round, since a push dismisses stale approvals.
- Released as 0.1.1, because the stubs call `@v0.1`: requiring pr-checks before `v0.1` has
  `pr-checks.yml` would block every merge.
## Reusable pr-checks workflow

- `.github/workflows/pr-checks.yml` has three jobs, each installing agt from the workflow's
  own commit: `pr-size` (`pr-size --base origin/<base>`), `pr-issue` (new `agt pr-issue`)
  and `protected-paths` (`agt protected` on the PR's changed files).
- **No `run-checks`** (owner's decision): the project's own CI runs its tests; the "agt:
  review" ruleset will require those checks by name instead (phase 3 PR 6).
- **`agt pr-issue`**: the PR description must close an issue with a GitHub closing keyword
  (`Closes #7`, `fixes o/r#7`), and every issue named that way must exist and be an issue.
  A 404 is a failure of the PR; other GitHub errors are errors.
- **protected-paths is a flag, not a gate**: it fails (red) when the PR touches a protected
  path, so the lead sees it, but it won't be a required check: such changes are allowed
  once the lead approves them.
- `agt setup` writes the stub `.github/workflows/agt-pr-checks.yml` (pull_request opened,
  edited, synchronize, reopened; one run per PR, newer cancels older).
- VERIFY done on the sandbox (temporary PR #6, closed, branch deleted; stub calling this
  branch): check names are `pr-checks / pr-size`, `pr-checks / pr-issue`,
  `pr-checks / protected-paths` (caller job / called job). With no issue link: pr-size green
  (20 lines), pr-issue red, protected-paths red (`.github/` changed). After editing the
  description to `Closes #5`, the `edited` event re-ran it and pr-issue was green.

## agt setup writes the workflow stubs; phase 3 done

- `agt setup` commits `.github/workflows/agt-issue-lint.yml` (the `agt-` prefix keeps it
  apart from the project's own workflows). It calls agent-team's `issue-lint.yml` at
  `@v<pin>`, the pin read from the project's `.agentconfig` on the default branch (the
  installed X.Y for a new project), and is rewritten when the pin changes. `doctor` checks it
  through setup's check mode. No valid pin: setup stops, doctor reports the stubs as unknown.
- **Setup can't update files once the rulesets are on**: they refuse direct commits to the
  default branch. For now the rulesets are disabled for the run and setup re-enables them as
  its last step. Done that way on the sandbox, with the owner's go-ahead.
- Released `v0.1.0` + `v0.1` (`c2a2b3b`). CI's tag check passed; `uv tool install` from
  `git+https://github.com/Shawniz/agent-team@v0.1#subdirectory=tools` gave agt 0.1.0. This
  settles the open half of "VERIFY: install from a git ref with a subdirectory".
- Phase 3 "done when", live on the sandbox (issue #5, closed): opened with a failing body →
  `issues` run green, lint comment by `github-actions`, no `ready`; edited to pass →
  `ready` added, comment rewritten; edited to fail → `ready` removed, comment rewritten.
  `agt doctor` was clean afterwards.

## Phase 4 done: the reviewer App's approval counts

- After the owner gave the reviewer App Contents: write (setup step 5), `agt doctor` reports
  all three Apps `ok`, and the APPROVE already on sandbox PR #8 counted
  (`reviewDecision: APPROVED`, `authorCanPushToRepository: true`).
- A second merge attempt by `agt as engineer` (rule suite 5658908039): `pull_request` passed;
  `update` ("agt: only the owner merges") and the failing `pr-checks / pr-issue` check
  refused it. PR #8 was closed unmerged and its branch deleted.
- Phase 4 "done when" met: bot authorship and the reviewer approval VERIFY above.

## GitHub App identity (phase 4)

- **VERIFY on the sandbox (scratch PR Shawniz/agent-team-sandbox#8):**
  - A PR opened via `agt as engineer` has author `app/agt-team-engineer`; its commit's author
    and committer are `agt-team-engineer[bot]`.
  - **An App can't merge.** `agt as engineer` merging through the API got 405; the rule suite
    of that attempt shows "agt: only the owner merges" (`update`) failing on its own, besides
    the review and status-check rules. This closes the phase 2 VERIFY.
  - **The reviewer App's approval did not count with Contents: read.** The review was
    recorded as APPROVED, but `reviewDecision` stayed `REVIEW_REQUIRED`
    (`authorCanPushToRepository: false`); the rule suite said "At least 1 approving review is
    required by reviewers with write access."
- **The reviewer App gets Contents: write** (owner's decision, option A of three: a check
  run only the reviewer can post, or the owner approving, were the others). SPEC 10,
  `docs/setup.md` (step 5) and `apps.PERMISSIONS` changed. So that it can't push a change and
  approve it itself, the review ruleset will require the last push to be approved by someone
  else (`require_last_push_approval`, next PR).
- **Keys in the keychain are stored base64-encoded on one line.** VERIFY in a throwaway
  keychain (scratch file, not the login keychain): a multi-line PEM stored with
  `security add-generic-password -w` comes back from `find-generic-password -w` hex-encoded;
  a base64 line comes back unchanged and decodes to the identical PEM. agt decodes base64 and
  fails if the result isn't a PEM key (no guessing between encodings). Steps: `docs/setup.md`.
- **App tokens (JWT) are signed with `cryptography`**, agt's first runtime dependency (owner's
  decision). The standard library has no RSA; `uv tool install` pulls it in.
- **One installation token per `agt as` run**, limited to the project repo. Tokens expire after
  1 hour, so a longer session loses access; refreshing for long sessions is left to the
  launcher (phase 6) (owner's decision).
- **`agt.apps`** reads `~/.config/agt/apps.toml` (all three roles, positive integer IDs, a
  keychain item name; anything else is an error), signs the JWT (`iat` 60 s back for clock
  drift, 10 min in all), and mints the token with `repositories: [<name>]`. The bot's login
  is `GET /app`'s slug + `[bot]`; its commit email `<id>+<login>@users.noreply.github.com`
  uses `GET /users/<login>`. Live on the sandbox: all three roles minted a token
  (`agt-team-lead[bot]`, `agt-team-engineer[bot]`, `agt-team-reviewer[bot]`).
- **`agt doctor` checks each App** with its own JWT through `GET /repos/{o}/{r}/installation`:
  keychain item present (read without the secret), installed on the repo (404 = missing), key
  belongs to the App ID (401 = differs), installation ID as in `apps.toml`, and permissions
  exactly SPEC 10's plus `metadata: read` (extra permissions count as differs). Live on the
  sandbox: all three `ok`.
- **`agt as`** runs the command in its own place (`exec`) with `GH_TOKEN` and `GITHUB_TOKEN`
  replaced by the token, author and committer set to the bot, and git credentials from a
  helper added through `GIT_CONFIG_COUNT`. VERIFY (git 2.x, this laptop): an empty
  `credential.https://github.com.helper` entry first clears earlier helpers, including the
  system `osxkeychain` one, so git neither uses the owner's login nor stores the token. The
  helper reads the token from the environment, so it never appears in a process's arguments.
  Live: `agt as engineer` / `reviewer` on the sandbox saw only that repo; asking for a repo
  the App isn't installed on fails (GitHub 422, exit 1).
## Release refs: immutable vX.Y.Z, moving vX.Y

- Each release is an annotated `vX.Y.Z` tag (never moved) plus a `vX.Y` tag moved to the
  newest patch, because `version-check` already tells users to install `@v<pin>` and setup
  pins `X.Y`. The reusable workflows are called at the same refs. Steps: `docs/release.md`.
- CI runs on pushed `v*.*.*` tags and fails if the tag isn't `v` + the package version. The
  moving `vX.Y` tag doesn't match the filter, so moving it runs nothing.
- Tag protection (no deleting or moving `v*.*.*`) is a repo setting: owner step in
  `docs/setup.md`.
## Reusable issue-lint workflow

- `.github/workflows/issue-lint.yml` (`workflow_call`) runs `agt issue-lint <repo>#<N> --apply`
  with the caller's `github.token` (the stub grants `contents: read`, `issues: write`). It
  checks out only the project's `.agentconfig`, so lint settings and the agt pin apply.
- **agt comes from the workflow's own commit**: `job.workflow_repository` +
  `job.workflow_sha`, so the stub's `@vX.Y` pins workflow and tool together.
  VERIFY done on the sandbox: a stub calling the workflow at a branch of `agent-team`
  installed agt from that branch's commit (`14db585`), not the sandbox's. These `job.*` fields
  are only usable in steps (not job-level `if:` / `with:`) and not on GitHub Enterprise Server.
- **"Not ready" is a successful run**: exit 1 is already recorded on the issue (label +
  comment), so the step accepts it; failing runs would email the owner for every draft.
  Errors (exit 2) still fail the run.
- One run per issue at a time; a newer edit cancels the older run.
- Optional `issue` input (defaults to the event's issue), used for the live check: issue
  events run only from the default branch, which the sandbox ruleset guards.
- Live on the sandbox (issue #4, closed; temp branch deleted): failing body → NOT READY,
  comment by `github-actions`, run green; fixed body → `ready` added, comment rewritten.

## issue-lint --apply: the ready label follows the lint result

- `issue-lint <N> --apply` (phase 3, for the issue-lint workflow): pass adds `ready`; fail
  removes it and posts the failures as one comment, found again by the marker
  `<!-- agt:issue-lint -->` and rewritten in place, so edits don't pile up comments. A pass
  after a fail rewrites that comment to say the issue passes. `needs-info` is left alone:
  whether questions block an issue is draft-issue's call (owner's decision). The exit code is
  the lint result, as without `--apply`. `--apply` with `--file` or `--stage draft` is a usage
  error.
- `issue-lint <N>` now reads the issue through agt's GitHub client instead of `gh issue view`
  (the move planned in phase 1). `<N>` may also be `owner/name#N`, as for `routine`; GitHub
  failures stay exit 2. Intended difference from legacy: output names the issue as given
  (`o/r#7`), and a pull request number is refused.
- Live on the sandbox (issue #3, closed): fail posted the comment (exit 1); the same failures
  again changed nothing; after fixing the body, `ready` was added and the comment rewritten;
  breaking it again removed `ready` and rewrote the same comment (still one comment).

## agt doctor is setup in check mode; phase 2 done

- `doctor` runs every `setup` step with `apply=False` (report `missing` / `differs` / `ok`,
  write nothing), so what "configured" means lives only in setup and rulesets. On top it
  checks what setup can't fix: tools on PATH (`git`, `gh`, `claude`, `codex`) and that the
  project's `.agentconfig` pins this agt (`version_check.matches`, shared with
  `version-check`). Apps and keys join in phase 4. A missing ruleset on a private repo
  without Pro counts as a problem: merges aren't enforced.
- Phase 2 "done when", verified on the sandbox:
  - `agt setup` run again changed nothing, and `agt doctor` printed `doctor: clean` (exit 0).
  - A hand-changed label color made doctor exit 1 (`label ready: differs`); setup fixed it,
    and doctor was clean again.
  - Read-only on the private `agent-team`: labels missing, rulesets unavailable (no Pro).

## Rulesets on the default branch (agt setup)

- **Two rulesets**, because a bypass covers a whole ruleset. "agt: review" (PR with 1
  approving review, stale approvals dismissed, no force-push or deletion) has no bypass at
  all. "agt: only the owner merges" (`update` rule) is bypassed by the admin role, and only
  via pull requests.
- **The last push must be approved by someone other than its pusher**
  (`require_last_push_approval`, phase 4): the reviewer App has Contents: write so its
  approval counts, and must not approve a change it pushed itself.
- **Required status checks are left out** until the shared workflows exist (phase 3):
  requiring a check nothing reports would block every merge.
- **Matching** compares only the fields agt sets. GitHub adds defaults to `pull_request`
  parameters (`required_reviewers`, `allowed_merge_methods`, ...) and drops default ones
  (`update` comes back without parameters, so agt sends none). Other rulesets are left alone.
- **Private repo without Pro:** setup prints "rulesets: unavailable ... merges are NOT
  enforced" and goes on; any other 403 is an error.
- **Limitation:** with the rulesets on, setup can no longer commit a changed issue form
  directly (GitHub answers 409). Writing through a PR is left for when the forms change.
- VERIFY on the sandbox:
  - Rulesets made by hand from the same JSON read as unchanged.
  - Deleted ones were created, and a disabled one was re-enabled; the next run changed nothing.
  - A direct commit to `main` was refused (409).
  - With the review ruleset switched off, the owner merged a PR under "only the owner merges".
  - Still VERIFY: that a non-admin (an App) *cannot* merge needs a second identity (phase 4).

## 2026-12-05 agt setup writes the issue forms and .agentconfig; templates live in the package

- **Templates moved** from `tools/templates/` (SPEC 3 layout) to `tools/agt/templates/`.
  `setup` runs anywhere against `owner/name`, so it must write the files of the *installed*
  agt (matching the project's pin), not of some checkout; only the `agt/` folder goes into
  the wheel (checked with `uv build`). The issue forms are in the package too; this repo's
  `.github/ISSUE_TEMPLATE/` is kept identical by a test.
- **Writes go through the contents API** to the default branch, one commit per file. That
  works only before the ruleset (next PR) blocks direct pushes; setup will order them so.
- **Issue forms are team-owned:** updated when they differ. **`.agentconfig` is the
  project's:** created with `agt.version` = the installed X.Y, never overwritten.
- VERIFY done on the sandbox: the first run created the 3 forms and `.agentconfig`; the second
  reported all unchanged. A hand-edited `bug.yml` was updated back; a hand-edited
  `.agentconfig` was left as is.

## 2026-12-05 agt routine: what each condition reads

- **ready:** the issue's labels, case-insensitive (as GitHub matches labels).
- **Within budget:** the total in the issue's Size estimate ("~N lines"), parsed with
  issue-lint's section parser and pattern, against issue-lint's budget (`pr.maxLines`). No total
  means not routine.
- **Planned files:** `--paths`, else the `<file> <n>` entries in the Size estimate (the template
  asks for them). With neither, not routine: the protected and dependency checks need files.
- **No dependencies:** no planned file matches `DEPENDENCY_FILES` (manifests and lockfiles).
  This is checked on its own, so a project's `protected.path` (which replaces the defaults)
  can't switch it off. It fails closed: editing `pyproject.toml` for ruff config is also "not
  routine", and the lead decides.
- **No protected paths:** `agt protected`'s matcher on the remaining files.

Live run on the sandbox (issue #1, since closed): ROUTINE with `ready` and a 120-line estimate;
NOT ROUTINE for `--paths pyproject.toml migrations/1.sql` and after removing `ready`.

## 2026-12-05 Pin check skips install and setup; main was red after #15

Resolving the #15 conflict dropped `UNPINNED` from `cli.py`, so every command failed with a
`NameError` (CI on `main` failed from #15 on; #15 merged before its CI run finished). Restored,
and `install` and `setup` now skip the pin check too: neither acts on the project in the current
folder (`setup` takes `owner/name`), so that folder's pin is irrelevant to them. A required
`check` status (docs/setup.md, ruleset) would have blocked the merge.

## 2026-12-05 VERIFY: agt setup labels are idempotent (sandbox)

`agt setup Shawniz/agent-team-sandbox`, run twice: the first run created `needs-triage`,
`needs-info`, `ready`, `agent-filed` and `needs-owner`; the second reported all five
`unchanged` and made no writes. Labels match case-insensitively (as GitHub does) and existing
ones are corrected in place (`PATCH` with `new_name`); other labels are left alone.
`in-progress:<engineer>` labels are made by `agt claim` (phase 6), not by setup.

## 2026-12-04 VERIFY: skill folders; agt install

- Claude Code: personal skills are `~/.claude/skills/<name>/SKILL.md`
  (https://code.claude.com/docs/en/skills).
- Codex: the docs disagree (`~/.agents/skills` on developers.openai.com/codex/skills,
  `~/.codex/skills` in the create-skill guide). Tested on Codex CLI 0.172.0: a probe skill in
  each folder appeared in `codex debug prompt-input`, so both are read. `agt install` uses the
  documented `~/.agents/skills`. The probes were removed afterwards.
- `agt install` symlinks each `team/skills/<name>` into both folders, so pulling the checkout
  updates the skills. It never overwrites an existing folder; it reports a CONFLICT and exits 1
  after linking the rest. It prints the `wt.sh` source line rather than editing `~/.zshrc`.
- Skills are validated first: `name` must equal the folder name, `description` must be set,
  and an unquoted value containing `: ` is rejected (invalid YAML; a strict parser would drop
  the skill). `work-issue`'s description was unquoted with `: `; it is now quoted (no wording
  change; the skill itself is revised in phase 5).
- `agt install` is not run on the owner's machine by Claude; it is step 5 of `docs/setup.md`.
## 2026-12-04 Version pin and protected paths

- `agt.version` pin: `X.Y` accepts any installed `X.Y.*` (releases are tagged `vX.Y`);
  `X.Y.Z` must match exactly. Every command except `version-check` checks the pin first and
  refuses on a mismatch, printing the `uv tool install` line that fixes it.
- No pin: `agt version-check` fails ("not pinned"), but other commands still run. Refusing
  everything in an unpinned repo would break repos that only use `.agentconfig` for checks;
  `agt doctor` will report the missing pin. This repo now pins `0.1`.
- `protected.path` globs use the same matching as `pr.exclude` (`agt.paths.first_match`: path
  or basename, `*` crosses `/`). Defaults when none are configured: migrations, auth and infra
  directories (top level or nested), `.github/`, and common dependency manifests and
  lockfiles. Configuring any `protected.path` replaces the defaults, like the other list keys.
- New commands are `agt <name>` only; console-script aliases are kept for the five legacy
  names (SPEC 5).
## 2026-12-04 VERIFY: conditional requests are free

Live, read-only, against `Shawniz/agent-team-sandbox`: a repeated `GET /repos/{o}/{r}/labels`
with `If-None-Match` returned `304`, and `X-RateLimit-Remaining` was unchanged (4984 before
and after). The client returns the remembered body for a 304.

## 2026-12-04 GitHub client (SPEC 5.4)

- `agt.github.GitHub` is the only code that calls the GitHub API. It uses the standard library
  (`urllib`), so `agt` keeps zero runtime dependencies.
- Token: `GH_TOKEN`, then `GITHUB_TOKEN`, then `gh auth token`. It's never printed. Phase 2
  runs as the owner; App identities replace this in phase 4.
- Rate limits: an exhausted quota (`X-RateLimit-Remaining: 0`) makes the next request wait for
  the reset. 403/429 responses are retried after `Retry-After`, after the reset time, or with a
  60 s × 2^n backoff for secondary limits, at most 3 times. Other 403s fail at once.
- ETags are kept in memory per client. A persistent cache is added with the watcher (phase 6).
- `issue-lint <N>` and `wt-done` still use the `gh` CLI; moving them over is follow-up work.

## 2026-12-04 Rulesets need GitHub Pro or a public repo

`GET /repos/{o}/{r}/rulesets` on the private `agent-team` and `agent-team-sandbox` returns
403 "Upgrade to GitHub Pro or make this repository public". Owner's decision: make the
sandbox public so `agt setup`'s ruleset code can be built and verified. For real projects,
`agt doctor` reports "merge not enforced" until the owner chooses Pro or public.

## 2026-12-04 tools/legacy deleted; one-time exception to the 500-line limit

The legacy scripts were 687 lines (bash commands, `common.sh`, `issue-lint`, hook, README),
removed in one PR of deletions only. The owner approved this as a one-time exception to the
500-line PR limit (it would otherwise take two PRs) because pure removal needs no line-by-line
review. Behaviour is covered by the ported tests; parity results are recorded below.

## 2026-12-04 Legacy retired from the tests

- Parity is recorded below for every command. After the files moved, the `AGT_IMPL=legacy`
  switch was removed from the tests, and the two intended-difference tests now assert only the
  `agt` behaviour.
- `test_issue_lint.py` moved to `tools/tests/` and is now formatted and linted like other code.
  Four lines over 100 chars were split without changing behaviour: three inside fixture
  strings with a backslash continuation, one as implicit string concatenation. Checked: the
  fixture constants are byte-identical and the same 28 tests exist.
- Moved: `wt.sh` → `tools/shell/`, `issue.md` and `example.agentconfig` → `tools/templates/`
  (the latter as `agentconfig`), issue forms → `.github/ISSUE_TEMPLATE/` (now active on this
  repo; phase 3 copies them into projects).
- `wt.sh` is tested in bash and zsh (zsh is the owner's shell; CI installs it).

## 2026-12-04 Parity: wt-done

`tools/tests/test_wt_done.py` (15 tests) passes with `AGT_IMPL=legacy` (bash 5.3.20) and against
`agt`, using a local bare `origin` and a fake `gh`. All 57 characterization tests pass against
legacy. Intended difference: when `git fetch` fails, legacy (`|| true`) said nothing; the port
prints `warning: could not fetch <branch> from origin: ...` on stderr. Checks and exit code are
unchanged: it still compares against the last known `origin/<branch>`.

## 2026-12-04 Parity: pr-size

`tools/tests/test_pr_size.py` (10 tests) passes with `AGT_IMPL=legacy` (GNU bash 5.3.20 from
Homebrew) and against `agt`. All 42 characterization tests also pass against legacy on bash 5.
Intended differences:
- Unknown `--base` ref: legacy ignores git's failure (process substitution) and reports
  `0 lines changed ... OK`, exit 0. The port fails with `error: git diff --numstat ... failed`.
  A size gate that passes on a broken ref is a silent fallback.
- `--base` with no value: legacy dies with bash's "unbound variable" (exit 1); the port prints
  `error: --base needs a ref` (exit 1).
- Ties in the top-10 list are ordered by path, compared byte by byte. `sort -rn` breaks ties
  using locale collation, so mixed-case names can come out in a different order.

## 2026-12-04 Parity: wt-check, run-checks, pre-commit hook

`tools/tests/test_wt_check.py` (13), `test_run_checks.py` (8) and `test_pre_commit.py` (4) pass
with `AGT_IMPL=legacy` (system bash 3.2.57; neither script uses bash 4 features) and against
`agt`. No intended differences. Notes from writing them against legacy first:
- In the main checkout, `wt-check` (start mode) also reports the protected branch and the
  folder/branch mismatch, not only "main checkout".
- Any first argument other than `--commit` (e.g. `--help`) runs the checks without the header
  and without the clean-tree check. Kept as is for parity.
- git sends hook output to stderr.

## 2026-12-04 Parity: issue-lint

- Legacy contract: all 28 tests in `tools/legacy/tests/test_issue_lint.py` pass against
  `agt.issue_lint`; the only change to that file is its import block.
- CLI characterization (`tools/tests/test_issue_lint_cli.py`, 7 tests): pass with
  `AGT_IMPL=legacy` (python3 3.13.5, `tools/legacy/bin/issue-lint`) and against `agt`.
- Differences: a malformed `.agentconfig` is an error (see below), not silently ignored.

## 2026-12-04 Malformed .agentconfig is an error

Legacy `cfg` ran `git config ... 2>/dev/null` and fell back to the default on any failure, so
a syntax error in `.agentconfig` silently meant "use defaults". The port treats only exit 1
(key not set) as "use the default" and raises on anything else (e.g. exit 3, bad config line).
Intended difference from legacy (CLAUDE.md: no silent fallbacks); valid configs behave the same.

## 2026-12-04 VERIFY: install from a git ref with a subdirectory

`uv tool install "git+file://<repo>@<ref>#subdirectory=tools"` (uv 0.13.7) installs `agt` and
puts the `agt` script on PATH; `uv tool install ./tools` does too. Tested with a branch ref
over `file://`. Still to confirm at the first release: a tag ref over https from the private
repo (`git+https://github.com/Shawniz/agent-team@v0.1.0#subdirectory=tools`).

## 2026-12-04 CI action pins

`actions/checkout@v7` (floating major tag exists). `astral-sh/setup-uv` publishes no floating
major tag, so it is pinned to `v10.4.2`.

## 2026-12-04 Phase 1 plan

- **Layout.** As SPEC section 3: the package `agt` is `tools/pyproject.toml` + `tools/agt/`.
  The root `pyproject.toml` is a uv workspace root (not a package) that holds dev dependencies
  and ruff/pytest config, so the full check in CLAUDE.md runs from the repo root.
- **Python 3.13 only** (owner's decision, superseding "3.11+" in SPEC and CLAUDE.md, both
  updated): `requires-python = ">=3.13"`, `.python-version` 3.13, ruff targets py313, CI runs
  3.13 only.
- **Config reading.** `.agentconfig` is read with `git config -f`, as legacy did, so git-config
  parsing (case-insensitive keys, multi-valued keys, comments, booleans) is identical. Lookup
  order is unchanged: the current worktree's top level, then the main checkout.
- **Exit codes.** Ported bash commands keep exit 1 for usage and environment errors
  (`error: ...` on stderr). `issue-lint` keeps 2 for those, as legacy did.
- **Swallowed errors in legacy.** `wt-done` ignores a failed `git fetch` (`|| true`). The port
  keeps the exit code but prints a warning on stderr (CLAUDE.md: no silent fallbacks).
  `gh pr view ... || echo NONE` fails closed and is kept as is.
- **`gh` in phase 1.** `issue-lint <N>` and `wt-done` keep shelling out to `gh`. They move to the
  GitHub client (SPEC 5.4) when it exists.
- **Parity.** Characterization tests for each bash port run against both implementations
  (`AGT_IMPL=legacy` selects `tools/legacy/bin/*`). Each port PR records its legacy run here.
  `tools/legacy/` is deleted in the last phase 1 PR.
