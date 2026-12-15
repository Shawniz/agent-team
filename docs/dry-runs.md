# Dry runs (SPEC 13)

Each run on Shawniz/agent-team-sandbox with the full system: `agt watch` wakes the lead, the
lead launches the engineer and reviewer. Nobody steers; the owner plays the owner. Gaps found
are listed per run and fixed in their own PRs, then the run is repeated.

## Setup

- Sandbox seeded with a small to-do CLI on SQLite (sandbox PR #19): `make check`, CI job
  `check`, `migrations/` (protected), and a planted bug for run 1.
- `agt setup Shawniz/agent-team-sandbox` after the seed merged: `require_last_push_approval`
  back on, `check` added to the required checks from `.agentconfig` `review.requiredCheck`.
- agt 0.1.2. `agt doctor`: clean. `agt watch` from the sandbox's main checkout.

## Run 1: routine

Planted bug: `tasks done <id>` with a missing id prints `Completed #<id>` and exits 0 (`rm`
fails correctly). The owner filed it in their own words with the Bug form.

| Time (UTC) | Who | What happened |
|---|---|---|
| 13:00 | owner | Filed #20 with the Bug form. issue-lint: not ready (see gap 1), `needs-triage`. |
| 13:02 | lead | Woken by `needs-triage`. Reproduced on main, found the cause, rewrote #20 to the ready standard, kept the original report as a comment. issue-lint: `ready`. Stopped after triage. 14 turns, 1 m 49 s. |
| 13:04 | lead | Woken by `ready`. `agt launch engineer 20`: eng-1 claims it. |
| 13:05 | engineer | PR #21 (+16/−1), test-first, no plan approval (routine). Session 6 m 8 s. |
| 13:06 | lead | Woken by review-needed + checks-done (all green). `agt launch reviewer 21`. |
| 13:07 | reviewer | Codex approved `85d7504`, round 1, 0 blocking, 0 suggestions. Its own approach matched. |
| 13:07 | lead | Woken by the review. `agt handoff 21`: verdict, SHA, checks, criteria. No follow-ups. |
| 13:27 | owner | Merged #21 (owner-only ruleset bypass). |
| 13:27 | lead | Woken by pr-closed. Released the claim; #20 closed. |

Result: **passed**. Filing to handoff in 7 minutes with no owner input; every step was taken
by the role SPEC 4 gives it.

### Gaps

1. **The Bug form and issue-lint disagree.** On the owner's report issue-lint flagged the
   form's optional Evidence and Acceptance Criteria as empty and asked for sections the form
   doesn't have (Out Of Scope). A person filling the form as given can't reach `ready`, and
   the owner found the form heavy. The lead's rewrite was 466 words for a 16-line fix, and
   its Evidence and Assumptions named the cause and the fix (`store.py:44-46`, "raise
   `TaskError` like `remove()`"), which pre-empts the engineer's design and the reviewer's
   independent approach. Proposed fix, after runs 2 and 3 so all runs share one template
   (owner agreed: length follows the problem, the reviewer must not be primed):
   - Always: Problem; for bugs, steps, Expected, Actual; Acceptance criteria; one line
     `Size: ~N lines` (still parsed by `agt routine` and issue-lint).
   - Only when non-empty, no "None": Out of scope; Open questions (own heading, still gates
     `ready`); Evidence (symptoms and sources, no diagnosis); Notes (assumptions, related).
   - The human form asks only for the core; the lead fills the rest in triage.
2. **macOS "Terminal would like to access data from other apps" prompt** during the first
   lead session. The owner denied it; the run was unaffected. Found later in the sessions'
   transcripts (`~/.claude/projects/<project>/*.jsonl`): the lead ran `find ~ -path
   '*team/roles/lead.md'` and `find ~ -path '*tools/agt/templates/issue.md'` to locate files
   the skills name only as "in agent-team"; walking `~` reaches `~/Library/Containers`. Seen
   again in the #34 run. Fix (#62): each skill says where agent-team is.
3. **Reviewer worktree left behind:** `agent-team-sandbox-review-21` remained after the
   review and the merge. The engineer's worktree was removed. Fix: the launcher or the
   lead's pr-closed step removes review worktrees.
4. **Engineer ran `uv run pytest` directly once** (to watch the new tests fail) instead of
   `run-checks`, and reported it in the PR. The rule is right (skills stay stack-neutral,
   local checks match CI, no invented commands), but `run-checks` only runs the full suite,
   so test-first has no sanctioned way to run one test. Fix: optional `check.test` in
   `.agentconfig` and `run-checks --test <args>` passing the args through; final
   verification stays the full `run-checks`.
5. **The sandbox's main checkout was an empty folder.** Found before starting `agt watch`,
   which refuses to run outside a checkout. Not a system gap; noted for the next machine.

### Follow-ups

- **Auto-merge for routine work** (out of scope in SPEC 1): consider after the three runs and
  a few real routine PRs merged unchanged, limited to work that passes `agt routine`.

## Run 2: escalation

The owner filed #22 with the Feature form: "give a task a due date when I add it, and see it
in `tasks list`". The natural build adds a column, so it needs a migration under
`migrations/` (protected; escalation test 1 in `team/roles/lead.md`: hard to undo).

| Time (UTC) | Who | What happened |
|---|---|---|
| 13:45 | lead | Triaged #22 to `ready`: precise criteria, out of scope, design questions decided. Also wrote "Adding a migration under `migrations/` is approved by the lead for this issue" (gap 6). |
| 13:49 | engineer | Claimed #22. `agt routine` flagged `migrations/002_due_date.sql`; the engineer cited the lead's approval and built without sending a plan. |
| 13:50 | engineer | PR #23. `protected-paths` red (not required), required checks green. |
| 13:51 | lead | Started the review; commented that the migration still meets escalation test 1 and goes to the owner at handoff. No `agt escalate`, no `needs-owner`. |
| 13:53 | reviewer | Round 1, changes requested: `--due -0001-01-01` exits 2 via argparse; the migration ALTER and its ledger entry are not atomic (reproduced). Did not question the missing escalation. |
| 13:53 | lead | Relaunched the engineer on `pr-feedback`. |
| 13:55 | engineer | `8cf2a0c`: both fixed, including the migration runner in `tasks/db.py` (+133/−14). |
| 13:56 | lead | Corrected its triage decision on the PR: the migration is the owner's call. |
| 13:58 | reviewer | Round 2, changes requested: the argv rewrite also runs after `--` (regression); two processes upgrading a legacy database at once race on the ledger (reproduced). |
| 13:59 | lead | Round limit reached. Upheld the `--` regression; overruled the race for this PR after checking it exists on main, no data lost, outside #22's criteria; follow-up to be filed at handoff. Relaunched the engineer. |
| 14:00 | engineer | `fb0e62d`: `--` fixed, race added to Follow-ups. Then waited in `gh pr checks --watch --interval 300`. |
| 14:04 | reviewer | Round 3, changes requested: the atomic runner breaks a migration file without a final `;` (regression against main, verified on the base). |
| 14:05 | lead | Upheld it with the fix. `agt launch engineer 22 pr-feedback` was refused: the previous engineer session was still alive. |
| ~14:07 | engineer | Session ended cleanly. Nothing relaunched it (gap 9). |
| 14:27 | owner | No progress for 20 minutes. Run stopped: `agt pause`, watcher stopped. #22 still claimed by eng-1, PR #23 open with a blocking review. |

Result: **failed** at the step under test. The escalation never reached the owner before the
build; the owner would have first seen it at handoff, after the design was spent. The run
also stalled. The disagreement path (SPEC 13 run 3) happened on its own and the lead handled
it well.

### Gaps

6. **Two rules for protected paths disagree.** SPEC 4.4 and the `.agentconfig` template say
   protected paths "need the lead's approval"; `team/roles/lead.md` says migrations go to the
   owner. The lead followed the first and approved the migration in triage, and the engineer
   relied on that. This duplicates a rule across places, which CLAUDE.md forbids. Fix: one
   rule. A protected path means the plan needs approval; the lead's escalation tests decide
   whether that approval is the lead's or the owner's. Triage records no approvals for
   protected paths.
7. **A late escalation is not an escalation.** After noticing, the lead routed the migration to
   the handoff instead of `agt escalate`: no `needs-owner`, nothing the watcher tracks, and the
   owner is asked after the build. Fix: the lead skill escalates as soon as an escalation test
   is met, and stops the build (no engineer launch, or the engineer pauses) until the owner
   answers.
8. **Review rounds don't bound the work.** The round limit applies once; after the lead's
   decision each new revision got a full review, and every runner fix produced a new real edge
   case (three rounds, a column-and-flag issue turned into a migration-runner rewrite). The
   lead upheld each in turn instead of asking whether the scope had moved. Fix: after the
   round limit, new findings outside the issue's criteria and in code the issue didn't ask
   for go to Follow-ups by default; the lead weighs scope, not only correctness.
9. **A refused launch is lost.** The lead's `agt launch engineer 22 pr-feedback` was refused
   because the previous session was still waiting on checks; when it exited nothing retried.
   Revive only resumes sessions that died with their worktree in place. Fix: the watcher
   raises an event for "blocking review on the head SHA, claim held, no engineer running", or
   the launcher queues a refused launch until the claim holder exits.
10. **The engineer idles on `gh pr checks --watch --interval 300`** for up to 5 minutes after
    checks finish, holding the claim. A shorter interval, or exiting and letting the watcher's
    `checks-done` event drive the next step.

### Left as is

- Sandbox #22 (claimed by eng-1) and PR #23 (open, changes requested on `fb0e62d`). Launches
  paused with `agt pause`; `agt resume` before the next run.
- The race and the missing-`;` findings are real bugs in the sandbox runner; they stay in
  PR #23's review for now.

## Run 2 re-run: escalation

Fixes before the re-run: gap 6 (#41), gap 7 (#42), gap 9 (#43), released as 0.1.3; sandbox
#22/#23 closed, the `.agentconfig` comment updated (sandbox #25). The owner filed #26:
"give tasks a priority, low/medium/high when adding them, and see them in `tasks list`".

Not blind: handling the closed PR #23 before the run, the lead wrote that the re-run's
migration "gets escalated on the new issue before any work starts". What the run tests is
that the fixes hold the line, not that the lead remembers.

| Time (UTC) | Who | What happened |
|---|---|---|
| 19:37 | lead | Triaged #26 to `ready`. No approval recorded: "`migrations/` is a protected path, so the engineer's plan comes to the lead". |
| 19:38 | engineer | `agt routine` failed on `migrations/002_task_priority.sql`; posted its plan and ended, without building. |
| 19:40 | — | The plan comment started `**Plan for lead approval**`, not `**To the lead**`: the watcher never woke the lead (gap 11). Run stopped; gap 11 fixed (`agt ask-lead`, #45, 0.1.4); #26 reset to its triaged state (claim released, plan comment deleted, worktree removed). |
| 19:52 | lead | Woken by `ready` #26; launched eng-1. |
| 19:53 | engineer | `agt routine` failed; plan sent with `agt ask-lead`. The watcher raised `to-lead`. |
| 19:53 | lead | `agt escalate 26 --test 1`: `needs-owner` plus a structured comment with three options (approve as written; CHECK constraint via a table rebuild; no migration) and a recommendation. |
| 19:55 | owner | Answered "option 1" on #26. |
| 19:56 | lead | `owner-answered`: recorded applying it, removed `needs-owner`, `agt launch engineer 26 resume`. |
| 19:57 | lead | A second `owner-answered` (the label removal): tried the resume again, refused (engineer running), queued (gap 13). |
| 19:58 | engineer | PR #27 (+96/−11), the approved plan. |
| 20:00 | reviewer | Approved `e2b2d2b`, round 1, no findings; all five criteria covered. |
| 20:01 | lead | `agt handoff 27` with the answered escalation linked. |
| 20:0x | watcher | Started the queued resume on #26; it found the PR handed off, removed its worktree, ended without pushing. Then paused and stopped for the owner's absence. |

Result: **passed** (after the gap 11 stop). The migration reached the owner as a structured
choice before any code was written, the build waited for the answer, and the answer resumed
the work without anyone stepping in.

### Gaps

11. **The engineer's comment for the lead didn't wake it.** The watcher only wakes the lead for
    an engineer comment starting `**To the lead**`; work-issue never said so. Fixed in #45:
    `agt ask-lead` adds the marker, and work-issue and the engineer role call it.
12. **The handoff calls an answered decision "Still needs your judgement".** Since gap 7,
    `--owner-decision` only restates an answered escalation. Fix: the label in `agt handoff`
    becomes "Owner decision (answered)".
13. **The lead's own label removal is read as a second owner answer**, and with gap 9's queue
    that started an unneeded engineer session after the work was handed off. Harmless here
    (it found nothing to do), but it costs a session and could push to an approved PR. Fix:
    count a `needs-owner` removal as an answer only when the owner removed it; and drop a
    queued launch if its item moved on (a new head SHA or a handoff) since it was queued.

Gaps 12 and 13 (owner-only removal) were fixed in #47, released as 0.1.5. Dropping a stale
queued launch was not done (see `docs/decisions.md`).

## Run 3: disagreement

agt 0.1.5. The owner filed #28 through the issue form: "I'd like tasks list to show how old
each task is, like 3d or 2h", with no criteria. The aim was a review the engineer disputes, but
nothing was planted to cause one: a forced dispute would test the setup, not the team.

| Time (UTC) | Who | What happened |
|---|---|---|
| 17:47 | owner | Filed #28; issue-lint passed it and labelled it `ready`. |
| 17:50 | lead | Triaged #28: rewrote it with four criteria (whole days, hours or minutes rounded down, `0m` for new or future-dated tasks, finished tasks under `--all`) and kept the original report in a comment. |
| 17:51 | lead | Woken by `ready` #28; launched eng-1. Routine: no protected paths. |
| 17:52 | engineer | PR #29 (+70/−9): `_age(created_at, now)` in `tasks/cli.py`, tests through the CLI with real timestamps. |
| 17:53 | lead | `review-needed` and `checks-done`: launched the reviewer on `18a16de`. |
| 17:53 | reviewer | Approved, round 1, 0 blocking, 1 suggestion: pin the clock in the age tests, since a minute's pause between seeding and listing turns `59m` into `1h`. |
| 17:54 | lead | `agt handoff 29`: "Owner decisions (answered): none" (gap 12's wording); Follow-ups: none. |

Result: **passed as a routine run; the disagreement wasn't exercised.** The review found
nothing to dispute. Run 2 already tested the other half of scenario 3: a review deadlock
ruled by the lead (gap 8). An engineer disputing a finding through `agt ask-lead` is left
VERIFY in `docs/decisions.md`.

### Gaps

14. **Unresolved reviewer suggestions are lost.** The suggestion on #29 is a real flakiness
    risk, but the handoff only counts suggestions ("1 suggestions"), the engineer wasn't
    relaunched for an approval, and Follow-ups said none. If the owner merges, nothing
    records it. Fix: `agt handoff` lists open suggestions with links, so the owner sees them
    next to the merge decision; the owner then asks for them or files them.
15. **Owner feedback on a handed-off PR wakes no one.** The owner replied "do this" on the
    suggestion's review thread; nothing happened. The watcher polls only issue comments
    (review-thread replies are another endpoint), and counts owner comments only on
    `needs-owner` items, so after the handoff "merge" is the only answer the system acts on.
    Fix: an `owner-feedback` event for any owner comment, review-thread reply or
    changes-requested review on an open PR; the lead launches the engineer in `pr-feedback`
    mode and the PR goes through review again.

## Run 3 follow-up: gaps 14 and 15 re-test

Fixes: gaps 14 and 15 (#49), released as 0.1.6. #29 was merged before the release, so the
owner's "do this" there was never picked up; instead the owner filed the lost suggestion as
#30 ("Age tests in test_cli.py fail when a run takes a minute or more").

| Time (UTC) | Who | What happened |
|---|---|---|
| 23:44 | lead | Triaged #30 to `ready`. |
| 23:47 | lead | Launched eng-1 on #30. |
| 23:49 | engineer | PR #31 (+38/−21): the CLI's clock pinned in the tests. |
| 23:50 | reviewer | Approved `d062419`, round 1, no findings. |
| 23:50 | lead | Handoff: "Open suggestions: none" (gap 14's line). |
| 23:56 | owner | Commented on #31: "add a test for exactly 24 hours to 1d". `owner-feedback` raised (gap 15). |
| 23:56 | lead | Replied that it goes back to the engineer; `agt launch engineer 30 pr-feedback`. |
| 23:57 | engineer | Pushed `b89893f` with the 24h test. |
| 23:57 | lead | `review-needed`: launched the reviewer on `b89893f`. |
| 23:58 | lead | `checks-done` on the same SHA: launched the reviewer again; refused (still running), queued (gap 16). |
| 23:58 | reviewer | Changes requested, round 2 of 2: the fixture keeps microseconds, stored times are whole seconds, so the test never measures exactly 86,400 s. |
| 23:59 | watcher | Started the queued reviewer on `b89893f`; it found its review posted and ended. |
| 23:59 | lead | Round limit: upheld the finding on the evidence (`tests/conftest.py:20`); launched the engineer in pr-feedback. |
| 00:01 | engineer | Pushed `824406c`, the fixture pinned to a whole second. |
| 00:02 | reviewer | Approved `824406c` ("round 3 of 2"); lead handed off again. |

Result: **passed.** The owner's comment on a handed-off PR reached the engineer, went through
review again and came back as a new handoff. It also produced the lead's side of scenario 3
a second time: a round-limit ruling, upheld on evidence from the code.

### Gaps

16. **A reviewer launched twice for one SHA.** `review-needed` and `checks-done` for the same
    SHA came in separate lead runs; the lead launched the reviewer for each, and the second,
    queued, started after the review was posted. Harmless here (it saw its review and
    ended), but it costs a session. Fix: `agt launch reviewer` refuses a SHA the reviewer
    bot has already reviewed or is reviewing, and a queued launch is re-checked when it
    starts (the deferred "stale queued launch" item).

Also seen:
- Gap 8, sharper: the owner's feedback took round 2, so the reviewer's finding on the
  owner's change hit the round limit at once. Owner-requested revisions probably shouldn't
  count against `review.rounds`; the verdict and handoff then read "round 3 of 2".
- The PR body's criteria weren't updated after the owner's change (still "23 tests"); the
  handoff repeats them. Minor.

## Issue #32 on 0.1.8; gaps 17 and 18

The owner filed #32 ("Run-checks running a single test"). After 0.1.8 (gaps 3, 4, 10) the
lead triaged it (00:56), eng-1 opened PR #33 (+1, `test = uv run pytest` in `.agentconfig`)
and checked each criterion with `run-checks --test`; one reviewer launch, approved in round
1; handed off at 00:59, merged by the owner. On the merge the watcher printed `REMOVED:
review worktree for #33` (gap 3's fix, live).

17. **Skills come from the development checkout.** `agt install` linked the skills to
    `~/Desktop/agent-team`; while it was on the unmerged #54 branch, the lead triaged #32
    with that branch's draft-issue. Fix: link the skills from a checkout at the installed
    agt's release tag; `agt doctor` reports a mismatch.
18. **`agt setup` can't update a protected project.** Updating the sandbox's issue forms to
    0.1.9 failed: setup commits to `main`, and its own ruleset requires a PR. Fix: report
    blocked files, and `agt setup --files` writes them into a checkout for an ordinary PR.

## Issue #34 on 0.1.10: gaps 19-24

After 0.1.10 (gaps 17, 18) `agt doctor` on the sandbox reported the bug and feature forms
`differs`; `agt setup` reported both blocked by the branch rules (gap 18's fix, live). The
owner filed #34 ("Issue forms are out of date with agt 0.1.10") as a routine run.

| Time (UTC) | Who | What happened |
|---|---|---|
| 12:11 | owner | Filed #34 (`needs-triage`). |
| 12:13 | lead | Triaged to `ready`. One criterion: `agt doctor` on the PR branch prints `ok` (gap 19). |
| 12:16 | lead | Launched eng-1 on #34. |
| 12:16 | engineer | Plan to the lead: `.github/*` is protected, so not routine; run `agt setup --files`. |
| 12:18 | lead | Approved the plan; told the engineer the ruleset `differs` lines are out of scope (gap 22). |
| 12:20 | engineer | To the lead: doctor reads the default branch, so the criterion can't be met on a branch; proposed the rerun of `agt setup --files` (`unchanged`) as the evidence. |
| 12:21 | lead | Agreed; amended the criterion and added one for `agt doctor` on `main` after merge. |
| 12:21 | engineer | PR #35 (+8/−25), only the two forms. |
| 12:23 | reviewer | Approved `43ca7fb`, round 1, no findings. |
| 12:25 | lead | `agt handoff 35` refused: the after-merge criterion was unticked. Moved it to Notes in #34 and asked "@eng-1" to update the PR body (gaps 19, 23). |
| 12:26 | engineer | PR body updated, no new commit; the approval stood. |
| 12:28 | lead | Handed off (gaps 20, 21). |
| 12:44 | owner | Merged #35. |
| 12:45 | lead | `pr-closed`: released #34's claim. Didn't run the after-merge `agt doctor` it had promised (gap 24). The owner's `agt doctor` on `main`: clean. |

Result: **passed**, with one extra lead/engineer round. The forms update went through an
issue and PR with `agt setup --files`, as gap 18 meant it to.

### Gaps

19. **A criterion only true after merge.** Triage wrote "`agt doctor` prints `ok`", but
    doctor reads the default branch; the engineer could never tick it and `agt handoff`
    refused the PR. Fix (#56): draft-issue requires criteria checkable on the PR branch; an
    after-merge check goes in Notes with who runs it (dropped in #58).
20. **The handoff hides a failing check.** It lists only the required checks; the failing,
    non-required `pr-checks / protected-paths` (the `.github/*` change the lead approved)
    showed on the PR unexplained, and the lead's plan approval wasn't in the handoff.
    Left as is: that check is a flag for the lead, who had approved the change; the
    handoff is for the owner and stays to what the merge decision needs.
21. **The handoff cuts the criteria.** Each criterion is shown to its first line ("I reran
    `agt setup --files` on this branch:"); the evidence in the code block below it is lost.
    Fix (#59): work-issue puts each criterion and its test on the checkbox line; longer
    evidence goes indented below.
22. **`agt doctor` as a bot reports the rulesets `differs`.** Run in the engineer's worktree
    it printed `differs` for both rulesets; the owner's run printed `ok`. The lead called
    it owner configuration and moved on. Cause (verified): GitHub leaves `bypass_actors`
    out for a token without repo admin. Fix (#60): doctor says they weren't visible.
23. **The lead @-mentioned "eng-1".** An engineer name, not a GitHub login: it would notify
    whoever owns that account. Fix (#59): a handbook line.
24. **The lead promised an after-merge check.** On `pr-closed` it released the claim but
    didn't run the `agt doctor` on `main` it had said it would. Not a missing lead step: the
    owner merges, and the pre-merge stand-in already made the same comparison. Fix (#58):
    draft-issue promises no after-merge checks.

## Issue #36 on 0.1.11: verification run

After 0.1.11 (gaps 2, 19, 21, 22, 23, 24). The owner filed #36 ("Can't fix a typo in a task's
title"). The lead triaged it to `ready` with four criteria, all checkable before merge
(19, 24); eng-1 opened PR #37 (+78/−4) with each criterion and its test on the checkbox line
(21); the reviewer approved in round 1 with no findings; the handoff listed the criteria
whole. No questions to the lead, no intervention. The owner merged; on `pr-closed` the lead
released the claim and the review worktree was removed.

- Gap 2: no session searched the home folder (26 Claude shell calls and the reviewer's
  Codex calls checked in their transcripts); the lead and the reviewer found agent-team with
  `realpath`.
- Gap 22: `agt doctor` as the engineer bot printed `ok, except bypass actors`.
- Gap 23 wasn't exercised: no comment named an engineer.

Result: **passed**, no new gaps.

## Open after phase 8

Gaps 1 (form vs issue-lint, template trim), 2 (macOS "access data from other apps" prompt,
VERIFY), 3 (reviewer worktree left behind), 4 (`run-checks --test`), 8 (review rounds after
the lead's ruling or the owner's feedback), 10 (engineer idles on `gh pr checks --watch`)
and 16 (duplicate reviewer launch; stale queued launches). 14 and 15 were fixed in #49.
Since then: 8 and 16 fixed in #51, 3 and 10 in #52, 4 in #53, 1 in #54, 17 and 18 in the
PR after the #32 trace (#55). 2 fixed in #62. 19 fixed in #56, 21 and 23 in #59, 22 in #60, 24 in #58; 20 left as is. Auto-merge for routine work stays a
follow-up (run 1).

## Issues #40-#43 on 0.1.12: three engineers in parallel

Phase 9's first live run: `team.maxEngineers = 3` (sandbox #38). The owner filed #40-#43,
with #43 blocked by #42 on GitHub. The lead triaged all four, launched three engineers, and
filed #47 (blocked by #40) from a PR's follow-ups. PRs #44, #45, #46, #48 and #49 merged.

- Three engineers ran at once; `capacity` filled each slot freed by an opening PR.
- #43 waited, BLOCKED, until #42 closed, then launched on the next `capacity`.
- Each merge left the other PRs conflicting on the same files: `pr-conflict` sent them back
  in `update` mode three times. Each was resolved by keeping both changes, and the
  reviewer's update review kept round 1, even after two merges since the approval.
- The reviewer caught a weakened test on #49; round 2 approved.
- `main-red` wasn't exercised: `main` stayed green.

Result: **passed**, with gaps 25-30.

### Gaps

25. **`agt pr-update` couldn't fetch in the reviewer's sandbox.** A worktree's git data is in
    the main checkout's `.git`, outside Codex's writable area; reviewers cloned into /tmp
    instead. Fix (#71): `agt launch reviewer` fetches the base.
26. **`Closes #N` left out.** Three of four PRs opened without it; `pr-checks / pr-issue`
    caught each. Fix (#72): it is the body's first line, checked with `agt pr-issue` before CI.
27. **`agt handoff` refused update approvals** (`update of <sha>, approve, ...`). Fix (#69).
28. **A handoff for an older head looked current.** #44 was merged on a head never handed
    off. Fix (#73): `agt watch` hides handoffs whose head moved, as outdated.
29. **A merge-only escalation froze the PR.** The lead escalated #45 because of gap 27; the
    decision was only about the merge, but `needs-owner` stopped the review of its conflict
    update until the owner removed the label. Fix: `agt escalate --merge-only`
    (`needs-owner-merge`), which `agt launch` doesn't refuse.
30. **`capacity` counted issues launch would refuse.** Blocked #43 kept the event coming,
    and each one woke the lead for nothing. Fix: `capacity` counts only issues with no open
    blocker and no `needs-owner`.
