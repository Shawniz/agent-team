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
   the owner found the form heavy. Fix: the form asks a person only for what issue-lint
   requires of a human report, or issue-lint applies the ready standard only once the lead
   has triaged. Here the lead's triage covered it.
2. **macOS "Terminal would like to access data from other apps" prompt** during the first
   lead session. The owner denied it; the run was unaffected. The source is not identified:
   lead results keep only the final message. **VERIFY** which tool call reads another app's
   container, and whether sessions should log their tool calls.
3. **Reviewer worktree left behind:** `agent-team-sandbox-review-21` remained after the
   review and the merge. The engineer's worktree was removed. Fix: the launcher or the
   lead's pr-closed step removes review worktrees.
4. **Engineer ran `uv run pytest` directly once** (to watch the new tests fail) instead of
   `run-checks`. It reported this itself in the PR. Minor: work-issue could say how to show
   a red test through `run-checks`.
5. **The sandbox's main checkout was an empty folder.** Found before starting `agt watch`,
   which refuses to run outside a checkout. Not a system gap; noted for the next machine.

### Follow-ups

- **Auto-merge for routine work** (out of scope in SPEC 1): consider after the three runs and
  a few real routine PRs merged unchanged, limited to work that passes `agt routine`.
