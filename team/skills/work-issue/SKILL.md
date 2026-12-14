---
name: work-issue
description: "Build a claimed, ready GitHub issue end to end: design, test plan, test-first build, self-review, and a PR ready for review. Also addresses reviewer findings on that PR. Use when an engineer is asked to work, build or fix issue #N."
---

# Work an issue

Pipeline: **draft-issue** (the lead writes the issue; it must pass `issue-lint`, and the issue-lint workflow labels it `ready`) → **work-issue** (the engineer builds it) → **review-pr** (the reviewer reviews it) → `agt handoff` (the owner decides the merge). This skill's one job is building; the issue is the lead's.

**agent-team** is the checkout this skill is in: `realpath <this skill's folder>/../../..` (the folder is a link; `realpath` follows it). Read the agent-team files named here from it; never search for them (`find ~` walks other apps' data and makes macOS prompt the owner).

Decision rights are in the engineer role (`team/roles/engineer.md` in agent-team). Whatever is above them goes to the lead (`team/roles/lead.md`), never straight to the owner: the lead decides or escalates.

Usage:
- `/work-issue <N>`: check, design, build, open a PR ready for review.
- `/work-issue <N> resume`: continue after the lead answered a plan or question on the issue, or after a session died mid-work.
- `/work-issue <N> pr-feedback`: address the reviewer's findings on this issue's open PR.
- `/work-issue <N> update`: this issue's open PR conflicts with its base; bring the base in and resolve.

Mechanical steps are `agt` commands (`wt-check`, `agt routine`, `run-checks`, `pr-size`, `pr-issue`, `wt-done`). Run them and act on their exit code; do not reimplement or work around them. If `wt-check` is not found, stop and report that `agt` is not installed (`docs/setup.md` in agent-team).

**Identity:** run every GitHub action (`gh ...`, `git push`) as `agt as engineer -- <command>`. **ENGINEER** is your name in the claim label `in-progress:<ENGINEER>`: the one `agt launch` started you with, or `engineer` in a session started by hand.

**Asking the lead:** when this skill says *send it to the lead*, write the evidence, the options and your recommendation to a file and post it with `agt as engineer -- agt ask-lead <N> --body-file <file>` (the issue's number, or the PR's once open). Only `agt ask-lead` wakes the lead; a plain `gh` comment is never seen. Then end the session, leaving the worktree in place; the lead's answer resumes it (`agt launch engineer <N> resume`, which runs `/work-issue <N> resume`).

**Size limit:** every PR stays under the line budget in `.agentconfig` (`pr.maxLines`, default 500). Keep everything you write short too: the PR description fits on one screen.

**Checks are the project's, not yours.** Tests, lint, formatting and type checks run only through `run-checks`, which uses the commands in `.agentconfig`. Never call linters, formatters or test runners directly, and never invent commands.

## Phase 0 - Workspace

The session must have been started inside its own worktree (by `agt launch`, `wt` or `wt-resume`). Do not create a worktree mid-session and try to move into it: edits and commits tend to keep landing in the original folder.

1. Run `wt-check` and show its output. If it fails, stop and pass on its message. Do not try to fix the workspace yourself.
2. Record **MY_BRANCH** from its output. Every file you edit must be under the current `pwd`; never edit by absolute path into another folder.
3. Confirm checks are configured: `git config -f .agentconfig --get check.command`. If it prints nothing, stop and report it: the project's setup is incomplete (`agt doctor`). Do not guess the commands.
4. Never run `git checkout`, `git switch` or `git worktree add`. If you think you need another branch, send it to the lead.
5. Read `CLAUDE.md` / `AGENTS.md` and any docs they point to for conventions.

Then go to phase 1, or jump ahead:

- **resume:** read the issue's comments (`gh issue view <N> --comments`) and, if a PR is open, its comments too. Restate where things stand in one short block (the lead's answer, what's done, what's left), run phase 1 again (the issue may have changed), then continue from the first unfinished phase.
- **pr-feedback:** go to the pr-feedback section.
- **update:** go to the update section.

## Phase 1 - Check the issue

1. **Gate:** `gh issue view <N> --json labels` must show `ready` and your claim, `in-progress:<ENGINEER>` (set by `agt claim`, which `agt launch` runs). Without `ready`, stop and report it to the lead: the issue isn't ready to build. Claimed by another engineer: stop. Not claimed at all (a session started by hand): run `agt claim <N> <ENGINEER>`; if it refuses, stop and pass on its message.
2. Read the issue (`gh issue view <N> --comments`). Check each `file:line` under Evidence still shows what it claims at current `origin/HEAD`; code moves between filing and building. If the evidence has drifted enough to change a criterion or the size, send it to the lead with what changed; don't rewrite the issue yourself.
3. Note the size estimate. Under 50 lines with an obvious fix means the small-issue lane in phase 2.
4. Explore the code it touches. Find existing patterns, helpers and similar features to reuse.

The issue's acceptance criteria are the definition of done for the rest of this skill.

## Phase 2 - Design

**Small-issue lane:** if the issue's size estimate is under 50 lines and the fix is obvious, choose the one design and note in one sentence why no alternative is worth considering. Skip the rest of this phase.

Otherwise:

1. Consider 2-3 genuinely different designs (not cosmetic variants): description, files touched, estimated diff size, trade-offs. An option estimated over the budget is not viable.
2. Weigh each on:
   - **Next-change test:** for a plausible future requirement, how many files change, and is it obvious where?
   - **Change vs bolt-on:** does it work with the existing design, or add a flag, special case or near-duplicate?
   - **Consistency:** does it match how the codebase already does this?
   - **Right layer:** does logic live where it belongs?
3. Choose the one a senior engineer would pick, and note why. If the honest answer is "change the existing abstraction first", that refactor is its own issue: send it to the lead.

## Phase 3 - Test plan and routine check

1. List the tests you will write: core behaviour, edge cases, failure modes. Each states the behaviour checked, not the implementation, and names the acceptance criterion it covers. Every criterion must be covered by at least one test. For changes with nothing to test (docs, config), say how you'll verify instead.
2. List existing tests affected and why.
3. Run `agt routine <N> --paths <every file the plan touches>`.
   - Exit 0 (routine): go straight to phase 4. No approval needed, and no plan is posted: the PR's Design section is the record.
   - Otherwise: send the plan to the lead (design, test plan, and `agt routine`'s reasons, on one screen) and end the session. Do this even if the issue says the change is approved: only the lead's reply to this plan approves it. On resume, build the plan as the lead approved or changed it.

## Phase 4 - Build, test first

1. Write the planned tests first. Run them with `run-checks --test <the test runner's arguments, e.g. a file or test name>` and confirm they fail for the right reason. If it says no `check.test` is configured, run the full `run-checks` instead.
2. Implement the chosen design until they pass.
3. Run `run-checks` until it is green:
   - On formatting or lint failures, run `run-checks --fix` first, review what it changed, then run `run-checks` again. Fix whatever remains by hand. If `--fix` says no fix command is configured, fix by hand.
   - Never get to green by suppressing: no new ignore comments (`# noqa`, `# type: ignore`, `eslint-disable`, `@ts-ignore`, `#[allow(...)]` and the like), no edits to linter, formatter or type-checker config, no skipped or deleted tests. If you can't make a check pass without suppressing it, send it to the lead.
   - Fix failures yourself; never report red as done.
4. Run `pr-size` after each meaningful chunk. If it fails, or is clearly going to, stop and send it to the lead: the issue needs splitting. Do not push on past the budget.
5. Rules while building:
   - Do not weaken or edit existing tests to make them pass. A test that looks wrong goes under **Follow-ups**.
   - Do not swallow errors: no broad try/except, silent fallbacks or default-on-failure returns unless the design calls for them.
   - No speculative abstractions (interfaces with one implementation, config for needs that don't exist).
   - Stay in scope: build exactly the acceptance criteria. When you find an unrelated problem, don't fix it and don't file it: note it for the PR's **Follow-ups** with its evidence (`file:line`, error text). Pre-existing lint failures in files you didn't touch are out of scope too.
   - If the planned change grows to touch files `agt routine` didn't see, run it again with the new paths.
   - If you discover the criteria are wrong or incomplete, send it to the lead; don't silently build something different from the issue.
6. The pre-commit hook guards the branch and runs the fast checks (`run-checks --fast`). If a commit is refused, read the hook's output: for lint or format failures, run `run-checks --fix` and commit again; for a branch-guard failure, stop and report it. Never use `--no-verify`.

## Phase 5 - Self-review

Review `git diff $(git merge-base HEAD origin/HEAD)...HEAD` against this checklist and fix what you find. Report anything you chose to leave.

- [ ] Every acceptance criterion is met and covered by a passing test.
- [ ] `run-checks` and `pr-size` pass, and the diff is proportionate to the problem.
- [ ] No new lint suppressions and no changes to linter, formatter or type-checker config.
- [ ] No new boolean flags or special-case branches that a better abstraction would remove.
- [ ] No duplicate of an existing helper or library function.
- [ ] Error handling surfaces failures instead of hiding them.
- [ ] Tests check behaviour, not mocks of the implementation. Existing tests weren't weakened or edited to make them pass.
- [ ] Names are specific (no new `utils`, `helpers`, `manager`, `process_data`).
- [ ] Each new module or class can be described in one sentence without "and".
- [ ] Consistent with existing patterns in the codebase.

## Phase 6 - Deliver

1. `run-checks` and `pr-size` must both pass. Push with `agt as engineer -- git push -u origin MY_BRANCH` (always name the branch explicitly).
2. Open the PR with `agt as engineer -- gh pr create`. Keep the body to one screen: its first line is `Closes #<N>`, then these sections:
   - **Summary:** what changed and why, 2-3 sentences.
   - **Acceptance criteria:** each criterion from the issue, ticked, with the test that covers it, all on the checkbox line; longer evidence (command output) goes indented below it, so the handoff still reads whole.
   - **Design:** the option chosen and the main alternative rejected, 2-3 lines; if the lead approved the plan, link that comment.
   - **Self-review notes:** anything from phase 5 left as-is, and why.
   - **Follow-ups:** out-of-scope problems found, one per line: what's wrong and its evidence (`file:line`, error text). Written so the lead can file them with `draft-issue` without redoing the investigation.
   - **Interventions:** each time the lead or owner stepped in, one line each, tagged `rubber-stamp`, `docs-gap`, `misunderstood-issue`, `real-problem` or `taste`.
   - **Proposed lessons:** from phase 7, if any.
3. `agt pr-issue <PR>`. If it fails, fix the body with `agt as engineer -- gh pr edit <PR> --body-file <file>` and run it again.
4. Wait for CI without tight polling: `agt as engineer -- gh pr checks MY_BRANCH --required --watch --interval 30`. If a check fails, reproduce it locally with `run-checks` where possible, fix it, push, and wait again. If CI fails on something `run-checks` passes, say so in the PR: the local and CI checks have drifted.
5. Delivery ends here: the PR is ready for review with required checks green. The reviewer picks it up.

## pr-feedback mode

1. Read the reviews on the PR: `gh pr view MY_BRANCH --json reviews,comments` and `gh api repos/{owner}/{repo}/pulls/<PR>/comments`. Work from the latest review, on the latest SHA. The owner's comments and replies since your last push are blocking findings: do what they ask, or send it to the lead if it goes beyond the issue.
2. **Blocking** findings: fix each in scope (phases 4-5 apply). If you think one is wrong, reply with your evidence and send the disagreement to the lead; don't leave it silently unfixed.
3. **Suggestions:** fix the ones worth it in scope; reply to the rest with one line on why not.
4. Push. The new SHA is the request for re-review. Reply to each finding saying what changed (or why not), with the commit.
5. Wait for CI as in phase 6 step 4.

## update mode

The PR no longer merges into its base: another PR changed the same lines first.

1. `git fetch origin`, then `git merge origin/<base>` (`gh pr view MY_BRANCH --json baseRefName`). Merge, never rebase: no force-push, and the merge commit shows the reviewer exactly how each conflict was resolved.
2. For each conflict, read what the other side changed and why: `git log --merge -p -- <file>` and the PR that commit came from. Resolve so both hold: the other PR's behaviour and this issue's criteria. Change nothing beyond the conflicts.
3. If they can't both hold (the other change contradicts this issue's design or criteria), don't pick a side: `git merge --abort` and send it to the lead with both changes.
4. `run-checks` must pass. Push, then reply on the PR: merged `<base>` after #<other PR>, and one line per conflicted file on how it was resolved.
5. Wait for CI as in phase 6 step 4.

## Phase 7 - Lessons

If the lead, owner or reviewer corrected something that would apply to future issues (a convention, a command, a design preference), write the exact line that would prevent it under **Proposed lessons** in the PR body: for the project's `CLAUDE.md` / `AGENTS.md` if it's project-specific, for the team handbook if it's general. If the lesson is a check that could be automated (a lint rule, a formatter setting, an `issue-lint` vague word), propose that instead: a rule enforced by a script beats a line of prose. Don't edit those files or check config in this PR.

## Phase 8 - Remove the worktree (last action)

Only once the PR is open and delivery is done. The session's folder disappears, so nothing can run after this.

1. Remove any lines you added to `.git/info/exclude`. Leave symlinks; `wt-done` removes them safely.
2. Run `wt-done`. It checks that nothing would be lost (clean tree, everything pushed, PR open or merged, no real ignored files), then removes the worktree and keeps the branch.
3. If it refuses, stop and report its output. Never remove the worktree another way, and never use `--force`.
4. End with one line: worktree removed, branch kept, PR link. Review findings come back through the lead (`agt launch engineer <N> pr-feedback`).
