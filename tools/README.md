# agt

The team's tooling: one Python package, one CLI (`agt <command>`). Ported commands also
install under their old names, so skills and hooks keep working.

| Command | What it does |
|---|---|
| `wt <branch>` | Create a branch + worktree next to the main checkout and start Claude in it (shell function, `shell/wt.sh`). |
| `wt-resume <branch>` | Same, for an existing branch (shell function). |
| `wt-check` | Start-of-session check: linked worktree, not a protected branch, folder matches branch, clean tree. Prints `MY_BRANCH=…`. |
| `wt-check --commit` | Branch guard only, used by the pre-commit hook. Commits in the main checkout pass. |
| `run-checks` / `--fast` / `--fix` | Run the project's `check.command` / `check.fast` / `check.fix` from `.agentconfig`. |
| `issue-lint <N>` / `--file draft.md` | Check an issue against the quality bar. Exit 0 = ready. `--stage draft` applies the lighter bar for `needs-info` issues. `<N> --apply` also sets or removes the issue's `ready` label and keeps one comment listing the failures. |
| `agt claim <N> <engineer>` | Claim an issue with the label `in-progress:<engineer>`. Exit 1 if another engineer holds it (also when two claim at once: the first labelled wins). |
| `agt release <N>` | Remove the issue's `in-progress:*` claim. |
| `agt events [--json]` / `--ack <id>...` | List the watcher's pending events, oldest first (`--json` for the lead), or mark them handled. Each change is queued once. |
| `agt watch [--once]` | Poll GitHub every `watch.interval` s (default 60; handled events kept `watch.keepDays`, default 7) as the lead's bot and queue what needs the lead: `needs-triage` and unclaimed `ready` issues, engineer comments starting `**To the lead**`, the owner's answers on `needs-owner` and `needs-owner-merge` items, PR head SHAs the reviewer hasn't reviewed, submitted reviews, finished checks, and PRs that no longer merge into their base. When a PR's head moves, hides the lead's handoffs for the older head as outdated. Catches up after sleep or a restart. Restarts engineer and reviewer sessions that died mid-work (at most twice in a row, then a `session-died` event for the lead). Wakes a headless lead (`claude -p /lead`, one at a time) when events are pending; `--no-lead` only queues. Runs in the foreground from the project's checkout; Ctrl-C stops it. |
| `agt launch engineer <N> [resume\|pr-feedback\|update]` | Start an engineer in the background: claim the issue (`eng-1`, `eng-2`, ...), make branch `issue-<N>-<slug>` in a worktree, run `/work-issue` headless as the engineer bot. `update`: its PR conflicts with the base. Refused while paused or at `team.maxEngineers`; BLOCKED while GitHub marks the issue blocked by an open one. Logged in `launches.log`. |
| `agt launch reviewer <PR>` | Start Codex (`$review-pr <PR>`) in the background on the PR's head SHA, in worktree `<main>-review-<PR>`, in Codex's workspace-write sandbox with network. Fetches the PR's base first, for `agt pr-update`. One per PR. |
| `agt pause` / `agt resume` | Stop / allow new launches for the repo (a flag in `~/.local/state/agt/<owner>/<name>/`). Running sessions carry on. Resuming queues a `resumed` event for the lead. |
| `agt guard` | Claude Code PreToolUse hook (`agt launch` wires it in): refuses recursive deletes (`rm -r`, `find -delete`, `git clean`) outside the session's folder, of the folder itself, of paths it can't resolve, or after a `cd`. |
| `agt pause` / `agt resume` | Stop / allow new launches for the repo (a flag in `~/.local/state/agt/<owner>/<name>/`). Running sessions carry on. |
| `agt pr-issue <pr>` | Fail unless the PR description closes an issue (`Closes #N`) that exists. |
| `agt pr-update <pr>` | For the reviewer: exit 0 (UPDATE) if the head only merges the base in since the last approval, listing the merges to check with `git show --remerge-diff` and the round it keeps; else 1 (FULL REVIEW) with why. Uses `origin/<base>` as it is, no fetch (the reviewer's launch fetched it; by hand, `git fetch` first). |
| `pr-size [--base <ref>]` | Fail if the branch diff vs base is over `pr.maxLines` (default 500), skipping lockfiles, generated and binary files. |
| `wt-done` / `--check` | Remove the worktree only if nothing would be lost: clean, pushed, PR open or merged, no real ignored files. Keeps the branch, never forces. |

## Install (once per machine)

```bash
uv tool install "git+https://github.com/Shawniz/agent-team@vX.Y#subdirectory=tools"   # the project's agt.version
agt install    # the skills, from the same release
echo '. "<path to agent-team>/tools/shell/wt.sh"' >> ~/.zshrc
```

To upgrade, run both commands again (`uv tool install --force ...`, then `agt install`);
`agt doctor` reports skills that don't match the installed agt. Then update each project's
agt files: `agt setup <owner/repo>` reports the ones its branch rules block; file an issue
for them, and the engineer runs `agt setup --files` in its worktree and opens the PR.

Needs Python 3.13, `git` and `gh`. Releases and their tags: `docs/release.md`.

## Set up a repo (once per repo)

```bash
cp <agent-team>/tools/agt/templates/agentconfig .agentconfig   # edit check.command etc., then commit
git config core.hooksPath <agent-team>/tools/hooks         # pre-commit: branch guard + fast checks
```

`agt/templates/issue.md` is the issue body `draft-issue` writes and `issue-lint` checks.
