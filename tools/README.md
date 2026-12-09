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
| `agt watch [--once]` | Poll GitHub every `watch.interval` s (default 60; handled events kept `watch.keepDays`, default 7) as the lead's bot and queue what needs the lead: `needs-triage` and unclaimed `ready` issues, engineer comments starting `**To the lead**`, the owner's answers on `needs-owner` items, PR head SHAs the reviewer hasn't reviewed, submitted reviews, finished checks, and PRs merged or closed. Catches up after sleep or a restart. Runs in the foreground; Ctrl-C stops it. |
| `agt pause` / `agt resume` | Stop / allow new launches for the repo (a flag in `~/.local/state/agt/<owner>/<name>/`). Running sessions carry on. Resuming queues a `resumed` event for the lead. |
| `agt watch [--once]` | Poll GitHub every `watch.interval` s (default 60; handled events kept `watch.keepDays`, default 7) as the lead's bot and queue what needs the lead: `needs-triage` and unclaimed `ready` issues, engineer comments starting `**To the lead**`, the owner's answers on `needs-owner` items, PR head SHAs the reviewer hasn't reviewed, submitted reviews, and finished checks. Catches up after sleep or a restart. Runs in the foreground; Ctrl-C stops it. |
| `agt watch [--once]` | Poll GitHub every `watch.interval` s (default 60) as the lead's bot and queue what needs the lead: `needs-triage` and unclaimed `ready` issues, engineer comments starting `**To the lead**`, the owner's answers on `needs-owner` items. Catches up after sleep or a restart. Runs in the foreground; Ctrl-C stops it. |
| `agt guard` | Claude Code PreToolUse hook (`agt launch` wires it in): refuses recursive deletes (`rm -r`, `find -delete`, `git clean`) outside the session's folder, of the folder itself, of paths it can't resolve, or after a `cd`. |
| `agt pause` / `agt resume` | Stop / allow new launches for the repo (a flag in `~/.local/state/agt/<owner>/<name>/`). Running sessions carry on. |
| `agt pr-issue <pr>` | Fail unless the PR description closes an issue (`Closes #N`) that exists. |
| `pr-size [--base <ref>]` | Fail if the branch diff vs base is over `pr.maxLines` (default 500), skipping lockfiles, generated and binary files. |
| `wt-done` / `--check` | Remove the worktree only if nothing would be lost: clean, pushed, PR open or merged, no real ignored files. Keeps the branch, never forces. |

## Install (once per machine)

```bash
uv tool install "git+https://github.com/Shawniz/agent-team@vX.Y#subdirectory=tools"   # the project's agt.version
echo '. "<path to agent-team>/tools/shell/wt.sh"' >> ~/.zshrc
```

Needs Python 3.13, `git` and `gh`. Releases and their tags: `docs/release.md`.

## Set up a repo (once per repo)

```bash
cp <agent-team>/tools/agt/templates/agentconfig .agentconfig   # edit check.command etc., then commit
git config core.hooksPath <agent-team>/tools/hooks         # pre-commit: branch guard + fast checks
```

`agt/templates/issue.md` is the issue body `draft-issue` writes and `issue-lint` checks.
