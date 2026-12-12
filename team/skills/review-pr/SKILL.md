---
name: review-pr
description: "Review one revision of a pull request independently, against its issue: form your own approach first, then judge the diff and its evidence, and post a GitHub review on the exact commit with blocking and suggestion findings. Use when asked to review PR #N."
---

# Review a pull request

Pipeline: **draft-issue** (the lead writes the issue; it must pass `issue-lint`, and the issue-lint workflow labels it `ready`) → **work-issue** (the engineer builds it) → **review-pr** (the reviewer reviews it) → `agt handoff` (the owner decides the merge). This skill's one job is the verdict on one revision; it reports findings and changes no code.

**agent-team** is the checkout this skill is in: `realpath <this skill's folder>/../../..` (the folder is a link; `realpath` follows it). Read the agent-team files named here from it; never search for them (`find ~` walks other apps' data and makes macOS prompt the owner).

Decision rights, independence and the round limit are in the reviewer role (`team/roles/reviewer.md` in agent-team). Problems with the issue itself, and disputes about your findings, go to the lead (`team/roles/lead.md`).

Usage: `review-pr <PR>`, run from a checkout of the project (the launcher starts you in one), so `.agentconfig` is readable.

**Identity:** run every GitHub command as `agt as reviewer -- <command>`. If `agt` is not found or `agt as reviewer` fails, see step 7.

## 1. Pin the revision

1. `gh pr view <PR> --json number,title,body,headRefOid,closingIssuesReferences,comments`.
2. Record **SHA** = `headRefOid`. You review this commit and nothing else.
3. **ROUND** = 1 + the number of earlier verdict comments on this PR (`comments` whose body starts `Review of `, step 6), not counting update ones (`: update of `). **LIMIT** = `git config -f .agentconfig --get team.reviewRounds` (default 2).
4. If `closingIssuesReferences` is empty, the PR has no issue to review against: that alone is a blocking finding; go to step 6.
5. `agt pr-update <PR>`. **UPDATE:** go to *Update review*. **FULL REVIEW:** carry on.

## 2. The issue, before the diff

1. `gh issue view <issue> --comments`. Read the problem, acceptance criteria, out of scope, size estimate, and any decisions the lead recorded.
2. **Soundness:** would two engineers agree on when each criterion is met? Is anything contradictory, untestable or missing that the problem clearly needs? Note each problem for the lead; review against the criteria as written.
3. **Your approach:** before opening the diff, write down in a few lines how you would solve it: where the change belongs, what tests would prove each criterion, the failure cases that matter. This is what you compare the diff with; don't skip it.

## 3. The diff and its evidence

Read the diff at SHA: `gh pr diff <PR>` (confirm `gh pr view <PR> --json headRefOid` still gives SHA; if it moved, start again from step 1). Read the surrounding code where the diff alone doesn't tell you enough.

Check, and note each problem as a finding:

- **Criteria:** each criterion is met by the change and covered by a test that checks behaviour (not mocks of the implementation). The PR's Acceptance criteria section maps them; check the mapping is true.
- **Evidence:** `gh pr checks <PR> --required` are green for SHA. Tests fail without the change for the right reason (read them; would they pass on the old code?).
- **Correctness:** bugs, unhandled failure cases from the issue, errors swallowed by broad catches or silent fallbacks.
- **Safeguards:** no new lint suppressions, no weakened, skipped or deleted tests, no edits to linter or checker config.
- **Scope and size:** nothing built beyond the criteria; `pr-size` passes (it is a required check).
- **Design against your approach:** where the diff differs from yours, is it worse, or just different? Only worse is a finding.

## 4. The Design section, last

Now read the PR's **Design** and **Self-review notes**, and the lead's decisions on the PR. A finding the lead overruled is not raised again. Drop or downgrade any finding that is a deliberate, stated trade-off you accept; keep it if the reasoning doesn't hold, and say why.

## 5. Classify

Each finding: `path:line`, what is wrong, why it matters, and the criterion or rule it breaks.

- **blocking:** a criterion not met or not tested, a bug, a red required check, a broken safeguard, work beyond the issue's scope, or a design that will clearly cost more than it saves.
- **suggestion:** everything else worth saying. Keep these few.

**ROUND > LIMIT:** blocking only for what the reviewer role's *Rounds* allows past the limit; the rest are suggestions.

Verdict: `changes-requested` if any finding is blocking, else `approve`. Problems with the issue (step 2) aren't findings on the PR unless the diff also fails the criteria as written.

## 6. Post the review

1. Write the review to a JSON file outside the working tree (`$(git rev-parse --git-dir)/review-<PR>.json`):
   - `commit_id`: SHA; `event`: `APPROVE` or `REQUEST_CHANGES`;
   - `body`: your approach in 2-3 lines, then the findings without a line in the diff;
   - `comments`: one per finding on a diff line, `{"path", "line", "side": "RIGHT", "body"}`, each body starting `**blocking:**` or `**suggestion:**`.
2. Post it: `agt as reviewer -- gh api repos/{owner}/{repo}/pulls/<PR>/reviews --input <file>`.
3. Check it counts: after an `APPROVE`, `gh pr view <PR> --json reviewDecision` should give `APPROVED`. If it doesn't, the approval isn't eligible (see the reviewer App's permissions in SPEC 10); say so in the verdict line.
4. Post the one-line verdict as a PR comment: `agt as reviewer -- gh pr comment <PR> --body "<line>"`:
   - `Review of <SHA>: approve, 0 blocking, <m> suggestions (round <ROUND> of <LIMIT>).`
   - `Review of <SHA>: changes-requested, <n> blocking, <m> suggestions (round <ROUND> of <LIMIT>).`
   - Append, when they apply: `Issue problems for the lead: <one line each>.` / `Round limit reached with blocking findings: the lead decides.` (when ROUND ≥ LIMIT) / `Approval not eligible; verdict is chat-only.`

## Update review

Since your approval, the engineer only merged the base in to resolve a conflict. Review the resolution, not the PR again.

1. For each merge `agt pr-update` lists, run the `git show --remerge-diff` it prints: what the resolution changed compared with git's own merge. Read the base's side of each conflicted file too.
2. **Blocking** only: a resolution that drops or breaks either side's behaviour (this issue's criteria, or what the base's change did), a change beyond the conflicts, or a red required check (`gh pr checks <PR> --required`). Nothing else is raised again: the rest was approved.
3. Post as step 6, with ROUND = the round `agt pr-update` printed, and the verdict line `Review of <SHA>: update of <approved SHA, 7 characters>, approve, 0 blocking, <m> suggestions (round <ROUND> of <LIMIT>).` (or `changes-requested, <n> blocking`).

## 7. When the review can't be posted

If `agt as reviewer` fails, or GitHub refuses the review, don't post under any other identity. Report the verdict and findings in your output, starting with `Verdict is chat-only:` and the reason (the error text), and stop. The lead sees it and runs `agt doctor`.

End with one line: PR, SHA, verdict, counts, round.
