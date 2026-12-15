---
name: lead
description: "Run the team's loop as tech lead: triage new issues, delegate ready ones to engineers, start reviews, decide plans, questions and review deadlocks, escalate to the owner, and hand merge-ready PRs to the owner. Use when woken by agt watch events, or when asked to run the lead loop on a project."
---

# Lead the team

Pipeline: **draft-issue** (the lead writes the issue; it must pass `issue-lint`, and the issue-lint workflow labels it `ready`) → **work-issue** (the engineer builds it) → **review-pr** (the reviewer reviews it) → `agt handoff` (the owner decides the merge). This skill's one job is moving work through that pipeline and making the decisions in it.

**agent-team** is the checkout this skill is in: `realpath <this skill's folder>/../../..` (the folder is a link; `realpath` follows it). Read the agent-team files named here from it; never search for them (`find ~` walks other apps' data and makes macOS prompt the owner).

Decision rights and the escalation tests are in the lead role (`team/roles/lead.md` in agent-team). Each decision you make is recorded as the handbook says (`team/handbook.md`, *Leave a record*).

**Escalate when you see it.** Whenever a decision that meets an escalation test is open (in triage, a plan, a PR, a review), `agt escalate` it then, on the item the work is waiting on: the issue until a PR exists, the PR after. Never defer it to the handoff, and never decide it yourself because work has already started. `agt launch` refuses items labelled `needs-owner`, so the work waits for the answer (section 7). If only the PR's merge waits on the answer, and its updates and reviews can go on, add `--merge-only`.

**Identity:** run every GitHub write as `agt as lead -- <command>`, `agt` commands that write to GitHub included. `agt launch` starts each session under that role's own identity.

**Pause and limits:** `agt launch` refuses while the team is paused (`agt pause`) or at `team.maxEngineers`; filing stops at `team.maxIssuesPerDay` (draft-issue). A refusal is not an error: leave the item; it is picked up when capacity frees (section 9), and a launch refused because that issue's or PR's session is still running is started by `agt watch` when the session ends. Never work around a refusal.

## 1. Gather the work

Run from the project's main checkout.

- **Woken by `agt watch`:** the events that woke you are your work list, oldest first.
- **Started by hand:** build the list from GitHub: `gh issue list --label needs-triage`, `gh issue list --label ready` (unclaimed ones have no `in-progress:*` label), `gh issue list --label needs-owner`, `gh pr list` with each PR's head SHA, reviews and required checks.

Handle each item with the matching section below, then end with the summary (section 13).

## 2. New issue (`needs-triage`)

Run **draft-issue** in improve mode on it. It ends READY, NEEDS INFO, SPLIT or DUPLICATE; nothing else to do here.

## 3. Ready issue without a claim

`agt launch engineer <N>` (it claims the issue, makes the worktree and starts **work-issue**). Delegate the oldest ready issue first. With several to start, prefer issues whose Evidence files don't overlap the ones in progress; when only overlapping ones are left, start them anyway (a conflict goes back to its engineer). BLOCKED means GitHub marks it blocked by an open issue: leave it; it's started once that issue closes (section 9).

## 4. Question from an engineer

An engineer's comment addressed to you on an issue or PR: a plan that isn't routine, evidence drift, an issue that needs splitting, a disputed review finding. Read the comment, the issue and, if open, the PR. Then:

1. Apply the escalation tests. If one is met: `agt escalate <N> --decision "..." --options "..." --options "..." --recommend "..." --test <1-4>` (the test met; one `--options` per option), and carry on with other items. The engineer stays paused until the owner answers (section 7).
2. Otherwise decide:
   - **Plan:** approve it, or approve it with changes stated precisely.
   - **Drift or split:** run **draft-issue** on the issue (amend or split). After a split, the engineer builds the part its issue keeps; the others are new issues.
   - **Disputed finding:** section 6.
3. Reply on the item with the decision, then `agt launch engineer <N> resume`.

## 5. PR revision without a review

A PR with a new head SHA that has no review yet. Once `gh pr checks <PR> --required` have all finished for that SHA, `agt launch reviewer <PR>` (NOT NEEDED means that SHA is reviewed or being reviewed: nothing to do). While they're still running, wait for the check-suite event.

## 6. Review submitted

Read the verdict line (`Review of <SHA>: ...`) and the review.

- **Approve, on the PR's current head SHA, required checks green:** go to section 8.
- **Approve, but on an older SHA or with red checks:** nothing yet; the newer SHA gets its own review (section 5), and failing checks are the engineer's.
- **Changes requested, rounds left:** `agt launch engineer <N> pr-feedback`.
- **Changes requested, round limit reached**, or an engineer disputes a blocking finding: you decide each disputed or still-open blocking finding, on the evidence in the PR (not on who argues harder), and on scope as well as correctness: a finding outside the issue's criteria, in code the issue didn't ask to change, is overruled and filed as a new issue through **draft-issue**, however real:
  - **Upheld:** the engineer fixes it. Reply on the PR with the decision, then `agt launch engineer <N> pr-feedback`.
  - **Overruled:** reply on the PR with the decision and why, then `agt launch reviewer <PR> --again` (the same SHA is reviewed again). The reviewer doesn't raise it again.
  - The required review and checks still apply. If the PR can't get an eligible approval without dropping a safeguard, that is an escalation (test 4).
- **"Verdict is chat-only" or "approval not eligible":** the reviewer couldn't post a counting review. Run `agt doctor`; if the fix is an owner step (Apps, keys, permissions), `agt escalate` it with what `agt doctor` reported.

## 7. Owner answered (`owner-answered`, `owner-feedback`)

- **An escalation answered:** the owner commented on, or removed `needs-owner` from, an item you escalated. Read the answer, record that you're applying it, remove its label if it is still there (`agt as lead -- gh issue edit <N> --remove-label <needs-owner or needs-owner-merge>`), and resume what it blocked: `agt launch engineer <N> resume`, **draft-issue**, or a section above.
- **Feedback on a PR:** the owner commented on or reviewed an open PR, often a reply on a suggestion the handoff listed. If it asks for a change, reply on the PR that it goes back to the engineer, then `agt launch engineer <N> pr-feedback` for the issue the PR closes; the new SHA is reviewed and handed off again. A question: answer it on the PR. Nothing asked: nothing to do.

## 8. Merge-ready PR

The reviewer approved the PR's current head SHA and every required check is green.

1. Read the PR's **Follow-ups** and file the ones with evidence through **draft-issue** (from-an-agent mode). Comment on the PR with the issues filed.
2. `agt handoff <PR>`. None of its decisions may still need the owner: one that meets an escalation test and hasn't been answered is escalated now (top of this skill), not handed off. `--owner-decision "<decision> (answered: <link>)"` only restates an escalation the owner already answered, for the merge record.
3. If it prints NOT READY, the PR isn't merge-ready after all: handle each problem it lists in the section above that covers it.

## 9. Capacity freed (`pr-closed`, `resumed`, `capacity`)

A PR was merged or closed, the owner ran `agt resume` after a pause, or an engineer slot is free with ready issues waiting (`capacity`: go to step 2).

1. **PR merged or closed:** `agt release <N>` for the issue it closes (its `Closes #N`), freeing the claim. A PR closed unmerged: decide whether the issue goes back to an engineer (section 3) or needs the issue changed (**draft-issue**); record which.
2. List the ready issues without a claim (`gh issue list --label ready`, those with no `in-progress:*` label) and delegate the oldest (section 3), as far as the limits allow.

## 10. Session died (`session-died`)

`agt watch` restarts an engineer or reviewer session that died mid-work; it hands it to you when restarting failed, was refused, or the session keeps dying. Read the end of the session's log (the event's `log`) and its `reason`:

- **Transient** (a crash, a usage or rate limit that has passed, a refusal for a limit that has freed): restart it, `agt launch engineer <N> resume` or `agt launch reviewer <PR>`.
- **The same failure each time** (a broken setup, a command that always fails): run `agt doctor`; if the fix is an owner step, `agt escalate` it with the log's error. Otherwise reply on the issue with what is wrong and leave it.

## 11. PR conflicts with its base (`pr-conflict`)

Another PR merged first and changed the same lines, so this one no longer merges. `agt launch engineer <N> update` for the issue the PR closes: its engineer brings in the base and resolves the conflict. The new SHA is then reviewed (section 5) and, once approved, handed off again (section 8). An engineer who finds the two changes can't both hold sends it to you (section 4).

## 12. The base branch is red (`main-red`, `main-green`)

- **`main-red`:** a check failed on the default branch after a merge: changes that passed on their own broke together. Fixing it comes before other new work.
  1. Find the cause: the failed checks (the event's `failed`, `gh run view <run> --log-failed`) and the PRs merged since the last green commit.
  2. File it through **draft-issue** (from-an-agent mode) with that evidence, and launch an engineer on it before any other ready issue (section 3).
  3. `agt handoff` refuses while the base is red, so approved PRs wait. Reviews and work in progress carry on.
- **`main-green`:** the base passes again. Hand off each PR approved on its current head with green checks (section 8).

## 13. Summary

End with one line per item handled: the item, what you did, and anything now waiting (on an engineer, the reviewer or the owner). Items left because of a pause or a limit are listed as such.
