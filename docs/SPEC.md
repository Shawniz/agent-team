# agent-team: specification

This repo is the central home of an AI development team. It holds the team's tooling (`tools/`), its way of working (`team/`) and the shared CI it gives to projects. Projects depend on it like any other dev tool: by version.

This spec is the source of truth for building it. Where it marks something **VERIFY**, check the current behaviour (docs or a throwaway repo) before relying on it, and record what you found in `docs/decisions.md`.

---

## 1. Goal

The owner (a single person) should stop being the bottleneck in development. A team of agents handles routine work on its own:

- **Tech lead** (Claude): triages, writes and splits issues, delegates, resolves technical disagreements, escalates.
- **Engineer** (Claude, one or more): designs, tests, implements, opens PRs, fixes review findings, follows CI.
- **Reviewer** (Codex): independently reviews each PR revision against its issue.
- **Owner** (the human): merges PRs and decides escalations. Nothing else by default.

The owner receives a **reviewed, verified PR ready for a merge decision**. Earlier involvement only when a decision genuinely needs the owner (section 4.3).

## 2. Decisions already made

| Topic | Decision |
|---|---|
| Repo layout | One central repo (this one): `tools/` + `team/` + shared CI |
| Distribution | Tagged releases. Installed as a tool (`uv tool install git+<repo>@vX.Y`). Each project pins its version in `.agentconfig`; `agt` refuses to run on a mismatch |
| Language | Python 3.13, packaged with `uv`. Shell only for `wt` / `wt-resume` (they must `cd` the user's shell) |
| Identities | One GitHub App per role (lead, engineer, reviewer). Personal GitHub account (not an org) |
| Keys | App private keys in the macOS keychain. Agents only ever receive short-lived installation tokens |
| Polling | A script polls GitHub every 60 s (ETag-conditional). No agent polls. No webhooks for now |
| Where it runs | Owner's laptop. Must tolerate sleep (catch up and resume) |
| Scope now | One project repo |
| Merge | Owner only, enforced by GitHub rules, not just prose. Designed so it can later move to the lead or auto-merge by config |
| Review | By Codex, under the reviewer App. Max 2 review rounds, then the lead decides |
| Skills | Open agent-skills format (`SKILL.md` with `name` + `description`), shared by Claude and Codex. Installed into user-level skill folders, not committed into projects |
| Escalation channel | Interactive session: stop and ask in the terminal. Unattended: `needs-owner` label + structured comment; keep working on other things |
| Lead launches engineers | Yes, within limits (section 7.4) |

Out of scope for now: webhooks, a server, multiple project repos, auto-merge.

## 3. Repo layout (target)

```
agent-team/
├── CLAUDE.md                conventions for building this repo
├── docs/
│   ├── SPEC.md              this file
│   ├── decisions.md         log of VERIFY results and design decisions
│   └── setup.md             owner's manual setup guide (Apps, keys, install)
├── tools/
│   ├── pyproject.toml       package `agt`, console script `agt` + aliases
│   ├── agt/                 all logic (see section 5)
│   ├── shell/wt.sh          wt, wt-resume
│   ├── hooks/pre-commit
│   ├── templates/           issue.md, agentconfig, project CLAUDE.md/AGENTS.md stubs
│   ├── tests/
│   └── legacy/              the current bash + python scripts (reference; delete after port)
├── team/
│   ├── handbook.md          shared principles
│   ├── roles/               owner.md, lead.md, engineer.md, reviewer.md (decision rights)
│   └── skills/              draft-issue, work-issue, review-pr, lead (SKILL.md each)
└── .github/
    ├── ISSUE_TEMPLATE/      used by this repo and copied into projects by `agt setup`
    └── workflows/           reusable workflows projects call: issue-lint.yml, pr-checks.yml
```

**Where things live** (keep this separation strict):

| Kind of content | Location |
|---|---|
| Shared principles | `team/handbook.md` |
| Decision rights, escalation, who merges | `team/roles/*.md` |
| Workflow steps | `team/skills/*/SKILL.md` |
| Deterministic checks and mechanics | `tools/agt/` + CI |
| Project-specific settings and notes | the project's `.agentconfig`, `CLAUDE.md` / `AGENTS.md` |

Lessons learned: general ones go to the handbook (PR to this repo); project-specific ones to the project's `CLAUDE.md`.

## 4. Roles and decision rights

Write these into `team/roles/*.md`. Skills must name the **actual decision owner**, never "ask the human".

### 4.1 Owner
- Merges PRs (initially the only merger).
- Decides escalations (4.3).
- Can request draft-only mode for the lead ("draft, don't file").

### 4.2 Tech lead
Standing authority, within the project's written goals and constraints (`team/` handbook + project `CLAUDE.md`), to:
- decide whether an issue is ready; file, amend, split and close-as-duplicate issues (always via `draft-issue`);
- delegate ready issues to engineers and start engineer sessions (within 7.4 limits);
- resolve ordinary scope questions and cross-subsystem design questions;
- resolve reviewer/engineer disagreements, within required review and CI rules;
- record each decision as a one-line comment on the issue or PR (the owner audits after, not before).

### 4.3 Escalation tests (lead → owner)
Escalate when a decision is any of:
1. **Hard to undo:** database migrations, deleting data, irreversible production impact, large architectural changes.
2. **Costs money:** new paid services, more infrastructure.
3. **Changes what others depend on:** public APIs and integrations, security, privacy, data handling, licences of new dependencies.
4. **Changes an agreed product commitment**, or needs an exception to a mandatory safeguard (a check, a rule, a review).

Everything else is routine and stays with the team.

### 4.4 Engineer
Owns, for routine work: design, test planning, implementation, PR creation, review fixes, CI follow-through. **No plan-approval step for routine work.**

Work is routine when all hold (checked by `agt routine`, section 5.2): the issue is labelled `ready`; the size estimate is within budget; the planned change touches no protected paths; it adds no dependencies. Otherwise the engineer posts the plan to the lead, who approves or escalates.

When a decision exceeds the engineer's authority: send the lead the evidence, options and a recommendation (as an issue/PR comment tagging the lead), then continue other work if possible.

The engineer never writes or files issues. Out-of-scope problems go in the PR's **Follow-ups** with evidence; the lead files them with `draft-issue`.

### 4.5 Reviewer
Independent. Reviews the **exact PR revision** (record the commit SHA) against the issue:
1. Check the issue's goals and acceptance criteria are sound; problems with them go to the lead.
2. Form its own approach from the issue **before** reading the diff.
3. Compare the diff and its verification evidence (tests, CI) with the criteria and with its own approach.
4. Read the PR's **Design** section last, so deliberate trade-offs aren't flagged as mistakes.
5. Verdict: `approve` or `changes-requested`. Each finding is **blocking** or **suggestion**.

Reports findings only, never pushes code. Re-reviews the revised diff (new SHA). After 2 rounds with blocking findings outstanding, the lead decides; past that, only the ruled or requested change and regressions can block.

## 5. tools/: the `agt` CLI

One Python package, one CLI (`agt <command>`), with thin aliases for the existing names (`wt-check`, `wt-done`, `pr-size`, `run-checks`, `issue-lint`) so skills and hooks keep working.

### 5.1 Port (preserve behaviour)
Port everything in `tools/legacy/` with the same behaviour and exit codes. The legacy tests in `tools/legacy/tests/` must pass against the port (adapt imports only). Behaviour summary is in `tools/legacy/README.md`.

### 5.2 New commands

| Command | Responsibility |
|---|---|
| `agt version-check` | Fail if the installed `agt` doesn't match `.agentconfig` `agt.version` (run first by every other command in a project) |
| `agt routine <issue> [--paths <files>]` | Exit 0 if the work is routine per 4.4; else print why |
| `agt protected <files...>` | Exit 1 if any file matches `protected.path` globs in `.agentconfig` |
| `agt as <role> -- <cmd>` | Run a command as a role: mint an installation token for that role's App, export `GH_TOKEN` (and git credentials + author `<app>[bot]`), exec the command |
| `agt watch` | The poller (7.1) |
| `agt claim <issue> <engineer>` / `agt release <issue>` | The claim lock (7.2) |
| `agt launch engineer <issue>` / `agt launch reviewer <pr>` | The launcher (7.3); new work on an issue GitHub marks blocked by an open issue is refused (BLOCKED) |
| `agt pause` / `agt resume` | Stop / allow new launches (a flag file; `watch` and `launch` respect it) |
| `agt ask-lead <issue-or-pr> --body-file F` | Post an engineer's comment for the lead, starting with the marker `agt watch` wakes the lead for (7.1) |
| `agt escalate <issue-or-pr> --decision ... --options ... --recommend ... [--merge-only]` | Add `needs-owner` (or, when only the merge waits, `needs-owner-merge`) and a structured comment; print a terminal notice if interactive |
| `agt handoff <pr>` | Post the merge-ready summary (section 8) and notify the owner |
| `agt pr-update <pr>` | Exit 0 if the PR's head only merges its base in since the reviewer's last approval (an update: the reviewer checks the resolution, same round); else 1, a full review |
| `agt install` | Link `team/skills/*` from the installed agt's release (a checkout at its tag) into the user's Claude and Codex skill folders (**VERIFY** current folders) and install `wt.sh` sourcing instructions; `--source` links a working checkout |
| `agt setup <owner/repo>` | Configure a project idempotently: labels, issue templates, workflow stubs calling the reusable workflows, `.agentconfig` from template, ruleset on default branch (section 9). Once the rules are on, a file update is reported as blocked and goes through a PR: `agt setup --files` writes the files into a checkout |
| `agt doctor` | Report what's missing or misconfigured (tools, keys, Apps installed, labels, ruleset, version pin) |

### 5.3 `.agentconfig` additions
```ini
[agt]       version = 1.0
[protected] path = migrations/*   (repeatable; also auth/, infra/, .github/, dependency manifests)
[team]      maxEngineers = 1
            maxIssuesPerDay = 10
            reviewRounds = 2
[watch]     interval = 60
[check]     test = uv run pytest   (optional: `run-checks --test <args>` while building)
```

### 5.4 GitHub client
One module used by everything: conditional requests (ETag / `If-None-Match`), rate-limit headers respected, backoff on secondary rate limits, all calls through it. No other module calls GitHub directly (the `gh` CLI used by agents is separate).

## 6. team/: skills

All skills use the open format (`name`, `description` frontmatter) and refer to `agt` commands, never re-describe mechanics.

### 6.1 `draft-issue` (exists, `team/skills/draft-issue`)
Owned by the lead. Sole owner of issue formatting and linting: drafts, runs `issue-lint`, fixes failures, files or updates when authorised, verifies the posted issue, applies the state label. Revise only:
- "who approves" → the lead has standing authority to file (4.2); keep draft-only mode when the owner asks for it;
- replace "a human" / "the person" with the actual decision owner where it means the lead or owner.

### 6.2 `work-issue` (starting point in `team/skills/work-issue`, needs revision)
Engineer's workflow. Required changes:
- Remove `issue-lint` steps. The gate is: issue labelled `ready` and claimed by this engineer (`agt claim`).
- Keep the evidence-drift check; drift that changes criteria/size → lead, not owner.
- Remove the mandatory approval gate. Run `agt routine`: routine → proceed without approval; not routine → post plan to the lead and wait for the lead.
- Remove "post the plan on the issue"; the PR's Design section is the record.
- Replace every "ask the human" with the actual owner (lead, or owner via the lead's escalation).
- Run all GitHub actions via `agt as engineer -- ...`.
- `pr-feedback` mode handles reviewer findings and the owner's PR comments: fix blocking ones (the owner's count as blocking), reply on suggestions, push, request re-review.
- `update` mode handles a PR that conflicts with its base after another merged: merge the base in (never rebase), resolve so both changes hold, run checks, push; changes that can't both hold go to the lead.
- Wait for CI with `gh pr checks --watch --interval 30`: the session stays to fix a failure in context, and holds its slot only while CI runs.
- Deliver ends with the PR ready for review, not "wait for the human".

### 6.3 `review-pr` (new, reviewer / Codex)
Implements 4.5. Runs via `agt as reviewer`. Posts a GitHub review (`APPROVE` / `REQUEST_CHANGES`) on the exact SHA, findings labelled blocking/suggestion, plus a one-line verdict comment. If the review can't be posted as an eligible approval (see 10), the comment states the verdict is chat-only.

### 6.4 `lead` (new)
The lead's loop, woken by `agt watch` events: triage `needs-triage` (via `draft-issue`), delegate `ready` issues (`agt claim` + `agt launch engineer`), start reviews (`agt launch reviewer`), resolve escalated plans and review deadlocks, escalate to the owner per 4.3 (`agt escalate`), hand off merge-ready PRs (`agt handoff`). Respects pause and limits.

### 6.5 `team/handbook.md` and `team/roles/`
Handbook: principles only (small PRs; issue precision; tests prove criteria; no suppression to get green; deterministic over prose; one job per skill). Roles: section 4 verbatim in substance.

## 7. Orchestration

### 7.1 Watcher (`agt watch`)
Polls every `watch.interval` seconds, ETag-conditional. Watches: issues labelled `needs-triage`; `ready` issues without a claim; PRs needing review (new SHA without a review on it); submitted reviews; completed check suites; open PRs that conflict with their base (`pr-conflict`, once per head SHA); a free engineer slot while ready issues are launchable: unclaimed, not `needs-owner`, no open blocker (`capacity`); failed checks on the default branch's head (`main-red`, once per red spell; `main-green` when it passes again); a PR head that moved (no event: the lead's handoffs for an older head are hidden as outdated, section 8); `needs-owner` and `needs-owner-merge` items the owner has answered (comment by the owner or label removed); the owner's comments and reviews on a PR. Writes each change as a JSON event to a local queue (`~/.local/state/agt/<repo>/events/`), dedupes, and wakes the lead only when the queue is non-empty (**VERIFY** the best way to run a headless Claude session with a skill). State survives restarts and laptop sleep; on wake it catches up rather than replaying everything.

### 7.2 Claim lock
`agt claim` adds `in-progress:<engineer>` to the issue (fails if any `in-progress:*` exists). `agt release` removes it when the PR merges/closes or work is abandoned. **VERIFY** whether issues can be assigned to an App's bot user; labels are the default either way.

### 7.3 Launcher
`agt launch engineer <issue>`: claim, create the worktree (`wt` logic), start Claude headless with `/work-issue <N>` under the engineer identity, log the launch. `agt launch reviewer <pr>`: fetch the PR's head and base branch (the sandboxed session can't fetch, so `agt pr-update` uses the base as fetched here), then start Codex headless with the `review-pr` skill under the reviewer identity. **VERIFY** current headless flags for both CLIs. Launches log to `~/.local/state/agt/<repo>/launches.log`. A launch refused because the issue's or PR's session is still running is queued, and `agt watch` starts it when that session ends. On wake after sleep, detect sessions that died mid-work (claimed issue, worktree exists, no live process) and resume them with `wt-resume` + `/work-issue <N> resume`.

### 7.4 Limits
Max `team.maxEngineers` concurrent engineers (start: 1). Max `team.maxIssuesPerDay` issues filed by the lead. Only `ready` issues are launched, and nothing labelled `needs-owner` (engineer: the issue; reviewer: the PR). `needs-owner-merge` holds only the handoff: an update and its review go on. A reviewer isn't launched for a head SHA already reviewed or being reviewed, unless the lead asks again (`--again`, after overruling a finding). `agt pause` stops new launches immediately. A slot frees when an engineer session ends, usually as its PR opens; `agt watch` raises `capacity` when one is free and ready issues are unclaimed, so the lead fills it without waiting for a merge.

## 8. Merge handoff

When the reviewer approves the current SHA and required checks pass, the lead runs `agt handoff <pr>`, which posts and notifies:

- PR link and title, issue link
- Review verdict, SHA reviewed, rounds taken
- Required checks: status of each
- Acceptance criteria: ticked, with covering tests (from the PR body)
- The reviewer's suggestions on that SHA, with links (or "none"): the owner replies on one to have it done
- Owner decisions already answered for this work, with links (or "none"); an open one is escalated, not handed off (`agt handoff` refuses a PR labelled `needs-owner` or `needs-owner-merge`)

The handoff names the head SHA it is for. Once the head moves past it (an update, a fix), it no longer applies: `agt watch` (and the next `agt handoff`) hides it as outdated, collapsed by GitHub and marked **Outdated:** in its text, so the owner never merges on a handoff of an older head.

No handoff while a check is failing on the default branch: changes that passed on their own broke together. `agt watch` raises `main-red` (the lead files the fix first) and `main-green` (the lead hands off what waited). The project's CI must run on pushes to the default branch.

## 9. GitHub configuration (`agt setup`)

- **Labels:** `needs-triage`, `needs-info`, `ready`, `in-progress:<engineer>`, `agent-filed`, `needs-owner`, `needs-owner-merge`.
- **Issue templates:** bug and feature forms, blank issues off.
- **Workflows** (project stubs calling this repo's reusable workflows, pinned to the project's version):
  - `issue-lint.yml`: on issue opened/edited, run `issue-lint`; set or remove `ready`.
  - `pr-checks.yml`: `run-checks`, `pr-size`, PR links an issue, protected-path flag.
  - **VERIFY** a private repo's reusable workflows can be used by other private repos of the same personal account (requires the access setting on this repo).
- **Ruleset on the default branch:** required checks; required approving review (from the reviewer App; see 10); dismiss stale approvals on push; no bypass for any App; only the owner can merge.

Merge authority lives in roles + ruleset only, so moving it to the lead or auto-merge later is a config change, not a workflow change.

## 10. Identity (GitHub Apps)

| App | Contents | Pull requests | Issues | Checks |
|---|---|---|---|---|
| lead | read | write | write | read |
| engineer | write | write | write (comments) | read |
| reviewer | write | write (reviews only) | read | read |

- Installed only on the project repo (and this repo if dogfooding).
- `~/.config/agt/apps.toml`: per role, App ID + installation ID + keychain item name. Never the key.
- The lead needs Pull requests: write to comment on PRs (handoffs, its decisions on disputed findings); GitHub refuses PR comments with read (verified in phase 7; `docs/decisions.md`). With Contents: read its approval doesn't count and it can't merge.
- The engineer needs Issues: write to comment on its issue: questions for the lead come before a PR exists (verified in phase 6; `docs/decisions.md`). Its role forbids filing or editing issues.
- The reviewer needs Contents: write because GitHub counts approvals only from accounts with write access (verified in phase 4; `docs/decisions.md`). Its role keeps it to reviewing; the ruleset requires the last push to be approved by someone other than its pusher, so it can't approve its own changes.

## 11. Owner's manual steps (Claude can't do these; write them up in `docs/setup.md`)

1. Create the three GitHub Apps with the permissions above; generate a private key each.
2. Store each key in the keychain under the item names `agt setup` expects.
3. Install each App on the project repo.
4. Grant this repo's reusable-workflow access to the owner's other repos (if private).
5. Run `agt install`, then `agt setup <owner/project>`, then `agt doctor` until clean.

## 12. Build phases

Each phase: PRs of at most 500 changed lines, tests included; `agt`'s own checks green; the phase's "done when" demonstrated. Build each phase as its own issue(s) using this repo's own conventions as soon as they exist.

| # | Phase | Done when |
|---|---|---|
| 1 | Package skeleton + port legacy scripts | All legacy tests pass against `agt`; aliases work; pre-commit hook uses them |
| 2 | `version-check`, `protected`, `routine`, `install`, `setup`, `doctor` (no Apps yet) | `agt setup` on a scratch repo is idempotent; `doctor` reports clean |
| 3 | Reusable workflows + issue templates | Editing an issue in the scratch repo sets/removes `ready` correctly |
| 4 | Identity: `agt as` + `docs/setup.md` | A PR opened via `agt as engineer` shows the engineer bot as author; reviewer App approval VERIFY done |
| 5 | Skills: revise draft-issue, work-issue; write review-pr, lead; handbook + roles | Contradiction sweep done (no "ask the human" left; each rule in one place) |
| 6 | `watch`, `claim`, `release`, `launch`, `pause` | Watcher catches up after a simulated sleep; claim prevents double pickup |
| 7 | `escalate`, `handoff` | Owner receives a complete handoff on a scratch PR |
| 8 | Dry runs (section 13) | All three scenarios traced end to end, gaps fixed |

## 13. Dry-run scenarios

Run each against the scratch project and write the trace into `docs/dry-runs.md`:

1. **Routine:** a small bug → `draft-issue` (READY) → claim → engineer builds without approval → Codex approves → checks pass → handoff to owner.
2. **Escalation:** an issue needing a database migration → engineer's `agt routine` fails (protected path) → lead → `agt escalate` → owner answers → work continues.
3. **Disagreement:** reviewer blocks twice on a design point the engineer disputes → lead decides within its mandate → handoff notes the decision.
