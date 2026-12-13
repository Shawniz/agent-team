---
name: "draft-issue"
description: "Write or improve a GitHub issue to the team's ready standard: evidence, reproduction, precise acceptance criteria, size. Use when someone plans, describes or logs an issue, asks to triage or improve one, or an agent is asked to file issues such as a PR's Follow-ups."
---

# Draft an issue

Pipeline: **draft-issue** (the lead writes the issue; it must pass `issue-lint`, and the issue-lint workflow labels it `ready`) → **work-issue** (the engineer builds it) → **review-pr** (the reviewer reviews it) → `agt handoff` (the owner decides the merge). This skill's one job is the issue. It never designs or builds.

**agent-team** is the checkout this skill is in: `realpath <this skill's folder>/../../..` (the folder is a link; `realpath` follows it). Read the agent-team files named here from it; never search for them (`find ~` walks other apps' data and makes macOS prompt the owner).

It is the lead's skill: what the lead may decide, and what goes to the owner, is in the lead role (`team/roles/lead.md` in agent-team). Every GitHub write runs as the lead's bot, `agt as lead -- <command>`.

The aim is an issue that is right first time: precise enough that two engineers would build the same thing and agree on when it's done, and small enough to become one readable PR. A good draft needs no later scoping step.

The standard is the team template (`tools/agt/templates/issue.md` in agent-team), checked by `issue-lint`. `issue-lint` checks **structure**; you are responsible for **truth and precision**. A body can pass lint and still be wrong. If `issue-lint` is not found, stop and report that `agt` is not installed (`docs/setup.md` in agent-team).

## Modes

- **New, with a person:** the owner (or another person) is planning or describing an issue with you.
- **New, from an agent:** an agent has been asked to file issues, e.g. from a PR's **Follow-ups** (`gh pr view <PR> --json body`), a review, or a list.
- **Improve #N:** bring an existing issue up to standard (filed through a GitHub form, old backlog, or `needs-info` once its questions are answered). Same steps; you edit the issue instead of creating one.

## Outcomes

Every run ends with one outcome per issue:

- **READY:** passes `issue-lint` in full. The issue-lint workflow sets `ready`; this skill never sets it by hand.
- **NEEDS INFO:** what's missing is a fact only the reporter knows, or a decision only the owner can make. Passes `issue-lint --stage draft`, with the blocking questions listed. Label `needs-info`.
- **SPLIT:** too big for one PR. Becomes 2-5 sub-issues, each READY or NEEDS INFO.
- **DUPLICATE:** an open issue already covers it.

## Rules

- **One problem per issue.** Several problems become several issues; say so.
- **Problem, not solution.** A suggested solution is one line under Notes (`Suggested by <who>: ...`), never the goal.
- **Symptoms, not diagnosis.** Evidence says what happens and where; it never names the cause or the fix. The design is the engineer's, and the reviewer forms its own approach from the issue: a diagnosis in it decides both.
- **Don't invent.** Never make up criteria, numbers, steps or causes. What only the reporter knows or only the owner can decide becomes an open question.
- **Short.** Title at most 72 characters, saying what is wrong or missing ("Profile save returns 500 for emoji names", not "Bug in profile"). Problem at most 3 sentences. Length follows the problem: a small fix is a few lines. Out of scope, Open questions, Evidence and Notes appear only when they have something to say; never write "None".
- Drafts go in **DRAFTS** = `$(git rev-parse --git-dir)/drafts` (`mkdir -p` it). Git never tracks or shows it, so no files are left in the working tree.

## 1. Gather

- **With a person:** let them describe it, then classify: **bug** (something that worked or should work is broken) or **feature** (something new or changed). Look up everything you can in the code yourself. Then ask, in one round of at most 3 questions, only what you can't find out: usually how to reproduce and what they expected (bug), or who needs it and what they can't do today (feature).
- **From an agent:** collect each item and the evidence that came with it (`file:line`, error text, source PR). Items without evidence (hunches, style preferences) are listed in your output, not filed.
- **Improve #N:** `gh issue view <N> --comments`. Note what the reporter actually asked for, in their words, and any answers given since.

Record the commit you are working against: `git rev-parse --short origin/HEAD`.

## 2. Duplicates

Search with 2-3 different keyword sets: `gh issue list --state all --search "<keywords>"` and `gh pr list --state all --search "<keywords>"`. A true duplicate of an open issue (same problem, same expected outcome) → **DUPLICATE**: go to step 8. Anything related goes in **Notes** with one line on how.

## 3. Evidence

- Every claim about current behaviour goes in **Evidence** with a `file:line` reference at the recorded commit, or a link (log, dashboard, error tracker), or its source ("Reported by <who> in <where>", "Found in PR #<N>"). No source means it's an assumption, not evidence. Cite where the symptom shows (the failing command, the line that raises), not the line you'd change.
- **Bugs:** reproduce on current `main` with a test, script or CLI command (never against production or real user data). Record exact numbered steps, expected and actual output (exact error text). If you can't reproduce it, that's **NEEDS INFO**, asking the reporter for what's missing. Delete any scratch files afterwards.
- **Features:** only what the reader can't find quickly: a request's source, a constraint. Not where the change should go.
- **Assumptions:** low-risk inferences go under **Notes**, each with its basis. If being wrong would change a criterion, the design or the size, it's an open question instead.

## 4. Problem and acceptance criteria

- **Problem:** at most 3 sentences. What is wrong or missing, and who it affects.
- **Acceptance criteria:** 1-5 items, each `- [ ] Given <state>, when <action>, then <observable result>.`
  - Observable from outside: UI, API response, CLI output, stored data, emitted event or log line. Not implementation ("uses a cache").
  - Any quality word (fast, reliable, small...) comes with a number and unit.
  - Include the main failure case when there is one (bad input, timeout, permission denied).
  - Each must be checkable by a test; `work-issue` maps every criterion to at least one.
  - Each must be checkable on the PR branch before merge: the engineer ticks every one and `agt handoff` refuses a PR with any unticked. A result that only shows after merge (the default branch's state, a deploy, production) is not a criterion: write the pre-merge check that stands in for it (same comparison, same output). Don't promise checks after merge.
  - Self-check: could two engineers disagree on whether it's met? If yes, rewrite it.
- **Out of scope:** only nearby things a reader might expect this to do. Leave the section out otherwise.
- In improve mode, keep the reporter's intent. If you narrow, widen or change what they asked for, say so in step 7.

## 5. Open questions

Only for facts the reporter must supply and decisions that meet an escalation test (owner): `- [ ] <question> (blocks: <what it would change>)`. Ordinary scope and design questions are the lead's to decide: decide them and state the decision in the body. Never approve a plan in the issue (protected paths, dependencies): plans are approved when the engineer sends one. Don't turn real questions into assumptions to reach READY. Any unticked question means **NEEDS INFO**. Tick one (`- [x] ... Answer: ... (<where answered>)`) only when whoever it was for (reporter or owner) has answered it.

## 6. Size

1. Budget: `git config -f .agentconfig --get pr.maxLines` (default 500). Counts added + deleted lines, tests included, lockfiles and generated files excluded.
2. Anchor: `gh pr list --state merged --search "<area keywords>" --json number,title,additions,deletions --limit 10`. Pick the closest PR and note its size.
3. Estimate, tests included, rounded up, as one line after the criteria: `Size: ~<N> lines (tests included), like #<PR> (<size> lines)`.
4. At 80% of the budget or more → **SPLIT**: 2-5 sub-issues, each mergeable on its own and leaving `main` working (use the code's real seams, not feature flags unless the codebase already does), each drafted in full through steps 3-7, each stating its dependency ("after #A" or "independent"). Record each "after #A" on GitHub too, so `agt launch` holds #B until #A closes: `agt as lead -- gh api -X POST repos/{owner}/{repo}/issues/<B>/dependencies/blocked_by -F issue_id=$(gh api repos/{owner}/{repo}/issues/<A> --jq .id)`. A preparatory refactor that makes the real change small is often the best first one.

## 7. Draft, lint, present

1. Write the body to `DRAFTS/issue-<slug>.md` from the template. Delete the bug-only sections for features, and every optional section with nothing to say.
2. Run `issue-lint --file <draft> --type <bug|feature> --title "<title>"` and fix until it passes. If the only failures are unresolved open questions, the outcome is NEEDS INFO: then `issue-lint --file <draft> --stage draft ...` must pass instead.
3. Present on one screen: outcome, title and body, and in improve mode 1-3 lines on what changed from the original and why.

## 8. File or update

**Authority:** the lead files without asking. Two exceptions:
- **Draft-only mode:** when the owner has asked for drafts only, present them and stop; file nothing.
- **With a person:** take their edits before filing (re-lint after any).

At most 5 issues per run, within the lead's daily limit (`team.maxIssuesPerDay`); list the rest as drafts. Issues filed outside a conversation get the `agent-filed` label.

Run each `gh` command below as `agt as lead -- gh ...`.

**New issue:** `gh issue create --title "..." --body-file <draft> --label <bug|enhancement> [--label needs-info] [--label agent-filed]`.

**Improve #N:** first post the original as a comment (`Original report:` then every line quoted with `> `), then `gh issue edit <N> --title "..." --body-file <draft> --remove-label needs-triage` (add `--add-label needs-info` for NEEDS INFO; `--remove-label needs-info` when it becomes READY).

**Then, by outcome:**
- READY: run `issue-lint <N>` on the posted issue; it must pass. Once the issue-lint workflow run for the edit has finished, `gh issue view <N> --json labels` must show `ready`; if it doesn't, report that instead of adding the label.
- NEEDS INFO: `gh issue comment <N>` with only the blocking questions, each addressed to whoever must answer it (the reporter, or the owner via `agt escalate`) and with why it matters.
- SPLIT: create each sub-issue the same way, with `Part of #<parent>`; post a checklist of them on the parent.
- DUPLICATE: comment on the new item (or tell the person) with the existing issue and what makes it the same, then close it (`gh issue close <N> --duplicate-of <existing>`).

When filing from a PR, comment on the PR with the issues created. If a label doesn't exist, retry without it and report which was missing; don't create labels unasked.

End with the issue URL(s), each with its outcome. READY issues are delegated to engineers by the lead skill.