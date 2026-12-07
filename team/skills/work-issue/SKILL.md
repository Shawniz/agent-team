---
name: work-issue
description: "Work a GitHub issue end to end: understand it, propose design options and a test plan, wait for approval, then build test-first, self-review and open a PR."
---

<!-- STARTING POINT ONLY. This is the last agreed draft before the team roles were
defined. docs/SPEC.md section 6.2 lists the revisions it still needs. -->

# Work an issue

Pipeline: **draft-issue** (write the issue) → `issue-lint` (deterministic check) → **work-issue** (build it). This skill's one job is building. It doesn't write, rewrite or file issues.

Usage:
- `/work-issue <N>`: plan, wait for approval in the terminal, build, open a PR.
- `/work-issue <N> async`: plan, post it on the issue, end the session.
- `/work-issue <N> resume`: continue after an async plan was approved on the issue.
- `/work-issue <N> pr-feedback`: address review comments on this issue's open PR.

Mechanical steps are done by the `agent-tools` scripts (`wt-check`, `issue-lint`, `run-checks`, `pr-size`, `wt-done`). Run them and act on their exit code; do not reimplement or work around them. If `wt-check` is not found, stop and tell the human to install agent-tools (see its README).

There is exactly ONE approval gate (end of phase 3). Outside it, do not ask for permission to continue; only stop for genuine blockers or when a script refuses.

**Size limit:** every PR stays under the line budget in `.agentconfig` (`pr.maxLines`, default 500). Keep everything you write for humans short too: the plan fits on one screen, and so does the PR description.

**Checks are the project's, not yours.** Tests, lint, formatting and type checks run only through `run-checks`, which uses the commands in `.agentconfig`. Never call linters, formatters or test runners directly, and never invent commands.

## Phase 0 - Workspace

The session must have been started inside its own worktree (with `wt` or `wt-resume`). Do not create a worktree mid-session and try to move into it: edits and commits tend to keep landing in the original folder.

1. Run `wt-check` and show its output. If it fails, stop and pass on its message. Do not try to fix the workspace yourself.
2. Record **MY_BRANCH** from its output. Every file you edit must be under the current `pwd`; never edit by absolute path into another folder.
3. Confirm checks are configured: `git config -f .agentconfig --get check.command`. If it prints nothing, stop and ask the human to add `.agentconfig` (see agent-tools' `example.agentconfig`). Do not guess the commands.
4. Never run `git checkout`, `git switch` or `git worktree add`. If you think you need another branch, stop and ask.
5. Read `CLAUDE.md` and any docs it points to for conventions.

Then go to phase 1, or jump ahead for `resume` and `pr-feedback`:

- **resume:** read the plan comment and replies (`gh issue view <N> --comments`), restate the agreed plan in one short block, run phase 1 step 1 again (the issue may have been edited), then go to phase 4.
- **pr-feedback:** read the PR's review comments (`gh pr view MY_BRANCH --comments` and `gh api repos/{owner}/{repo}/pulls/<PR>/comments`). Make each requested change in scope, or reply explaining why not. Then do phases 4.3-6, push, and reply to each comment saying what changed. Skip phase 7 unless a comment taught a reusable lesson.

## Phase 1 - Check the issue is ready

1. Run `issue-lint <N>`. If it fails, stop: tell the human to run `draft-issue` on #<N> first, and show the lint output. Do not fix or rewrite the issue yourself.
2. Read the issue (`gh issue view <N> --comments`). Check each `file:line` under Evidence still shows what it claims at current `origin/HEAD`; code moves between filing and building. If the evidence has drifted enough to change a criterion or the size, stop and report what changed, and suggest running `draft-issue` on #<N> again.
3. Note the size estimate. Under 50 lines with an obvious fix means the small-issue lane in phase 2.
4. Explore the code it touches. Find existing patterns, helpers and similar features to reuse.

The issue's acceptance criteria are the definition of done for the rest of this skill.

## Phase 2 - Design

**Small-issue lane:** if the issue's size estimate is under 50 lines and the fix is obvious, give one design and one sentence on why no alternative is worth considering. Skip the rest of this phase.

Otherwise:

1. Propose 2-3 genuinely different designs (not cosmetic variants). Keep each to 4 lines at most: description, files touched, estimated diff size, trade-offs. An option estimated over the budget is not viable.
2. For each, say briefly how it fares on:
   - **Next-change test:** for a plausible future requirement, how many files change, and is it obvious where?
   - **Change vs bolt-on:** does it work with the existing design, or add a flag, special case or near-duplicate?
   - **Consistency:** does it match how the codebase already does this?
   - **Right layer:** does logic live where it belongs?
3. Recommend one and say why a senior engineer would pick it. If the honest answer is "change the existing abstraction first", say so: that refactor is its own issue, so stop and suggest filing it with `draft-issue`.

## Phase 3 - Test plan, then STOP (the approval gate)

1. List the tests you will write: core behaviour, edge cases, failure modes. Each states the behaviour checked, not the implementation, and names the acceptance criterion it covers. Every criterion must be covered by at least one test. For changes with nothing to test (docs, config), say so and say how you'll verify instead.
2. List existing tests affected and why.
3. Present the design and test plan together, on one screen, linking the issue rather than restating it.
4. **Stop and wait for approval.** In `async` mode, post the plan with `gh issue comment <N> --body-file ...`, end with "Resume with `wt-resume MY_BRANCH` then `/work-issue <N> resume`", and end the session. Leave the worktree in place.
5. If the human changes the plan, restate the final agreed plan in one short block before continuing. If the change alters the acceptance criteria, stop: the issue needs updating with `draft-issue` first, so the issue and the PR agree.

## Phase 4 - Build, test first

1. Write the agreed tests first. Run them and confirm they fail for the right reason.
2. Implement the chosen design until they pass.
3. Run `run-checks` until it is green:
   - On formatting or lint failures, run `run-checks --fix` first, review what it changed, then run `run-checks` again. Fix whatever remains by hand. If `--fix` says no fix command is configured, fix by hand.
   - Never get to green by suppressing: no new ignore comments (`# noqa`, `# type: ignore`, `eslint-disable`, `@ts-ignore`, `#[allow(...)]` and the like), no edits to linter, formatter or type-checker config, no skipped or deleted tests. If a suppression is genuinely right, stop and flag it with the reason.
   - Fix failures yourself; never report red as done.
4. Run `pr-size` after each meaningful chunk. If it fails, or is clearly going to, stop: the issue needs splitting with `draft-issue`. Do not push on past the budget.
5. Rules while building:
   - Do not weaken or edit existing tests to make them pass. If one genuinely must change, stop and flag it with the reason.
   - Do not swallow errors: no broad try/except, silent fallbacks or default-on-failure returns unless the plan called for them.
   - No speculative abstractions (interfaces with one implementation, config for needs that don't exist).
   - Stay in scope: build exactly the acceptance criteria. When you find an unrelated problem, don't fix it and don't file it: note it for the PR's **Follow-ups** with its evidence (`file:line`, error text). Pre-existing lint failures in files you didn't touch are out of scope too.
   - If you discover the criteria are wrong or incomplete, stop and say so; don't silently build something different from the issue.
6. The pre-commit hook guards the branch and runs the fast checks (`run-checks --fast`). If a commit is refused, read the hook's output: for lint or format failures, run `run-checks --fix` and commit again; for a branch-guard failure, stop and report it. Never use `--no-verify`.

## Phase 5 - Self-review

Review `git diff $(git merge-base HEAD origin/HEAD)...HEAD` against this checklist and fix what you find. Report anything you chose to leave.

- [ ] Every acceptance criterion is met and covered by a passing test.
- [ ] `run-checks` and `pr-size` pass, and the diff is proportionate to the problem.
- [ ] No new lint suppressions and no changes to linter, formatter or type-checker config (or each is flagged with a reason).
- [ ] No new boolean flags or special-case branches that a better abstraction would remove.
- [ ] No duplicate of an existing helper or library function.
- [ ] Error handling surfaces failures instead of hiding them.
- [ ] Tests check behaviour, not mocks of the implementation. Existing tests are untouched, or changes are flagged.
- [ ] Names are specific (no new `utils`, `helpers`, `manager`, `process_data`).
- [ ] Each new module or class can be described in one sentence without "and".
- [ ] Consistent with existing patterns in the codebase.

## Phase 6 - Deliver

1. `run-checks` and `pr-size` must both pass. Push with `git push -u origin MY_BRANCH` (always name the branch explicitly).
2. Open a PR with `gh pr create`, linking the issue (`Closes #<N>`). Keep the body to one screen, with these sections:
   - **Summary:** what changed and why, 2-3 sentences.
   - **Acceptance criteria:** each criterion from the issue, ticked, with the test that covers it.
   - **Design:** the option chosen and the main alternative rejected, 2-3 lines.
   - **Self-review notes:** anything from phase 5 left as-is, and why, including any flagged suppression.
   - **Follow-ups:** out-of-scope problems found, one per line: what's wrong and its evidence (`file:line`, error text). Written so `draft-issue` can file them later without redoing the investigation.
   - **Human interventions:** each time the human stepped in after the approval gate, one line each, tagged `rubber-stamp`, `docs-gap`, `misunderstood-issue`, `real-problem` or `taste`.
3. Wait for CI: `gh pr checks MY_BRANCH --watch`. If it fails, reproduce it locally with `run-checks` where possible, fix it, push, and wait again. If CI fails on something `run-checks` passes, say so in the PR: the local and CI checks have drifted.
4. Do not merge. Leave that to the human.

## Phase 7 - Lessons

If the human corrected something that would apply to future issues (a convention, a command, a design preference), propose the exact line to add to `CLAUDE.md` so the next agent doesn't need the same correction. If the lesson is a check that could be automated (a lint rule, a formatter setting, an `issue-lint` vague word), propose that instead: a rule enforced by a script beats a line of prose. Don't edit `CLAUDE.md` or check config without a yes. If no one is there to answer, put the proposal in the PR body under **Proposed lessons** and carry on.

## Phase 8 - Remove the worktree (last action)

The session's folder disappears, so nothing can run after this.

1. Remove any lines you added to `.git/info/exclude`. Leave symlinks; `wt-done` removes them safely.
2. Run `wt-done`. It checks that nothing would be lost (clean tree, everything pushed, PR open or merged, no real ignored files), then removes the worktree and keeps the branch.
3. If it refuses, stop and report its output. Never remove the worktree another way, and never use `--force`.
4. End with one line: worktree removed, branch kept, follow-ups via `wt-resume MY_BRANCH` then `/work-issue <N> pr-feedback`.
