# Releasing agt

Projects install agt from a git tag and pin it in `.agentconfig` (`agt.version`). On a
mismatch `agt` prints the install command for the pin: `@v<pin>`. So each release has two refs:

| Ref | Moves? | Installed by a pin of |
|---|---|---|
| `vX.Y.Z` | never: one tag per release, never deleted or re-pointed | `X.Y.Z` |
| `vX.Y` | yes: always the newest `vX.Y.*` | `X.Y` (what `agt setup` writes) |

The reusable workflows (`.github/workflows/`) are called at the same refs, so a project's
stubs pin `@vX.Y` like its `.agentconfig`.

## When

Release when merged changes should reach agents and projects (skills and workflows come from
the installed release, not `main`): usually before a run that tests them, or once a batch of
fixes is in. Ordinary PRs don't touch the version; the release is its own small PR.

## Steps

1. In a release PR: set `version` in `tools/pyproject.toml` to `X.Y.Z`, run `uv lock`, and note what
   changed in the PR body. A new `X.Y` means a project must change its pin to get it, so bump
   `Y` only for changes projects must opt in to (new required config, changed behaviour).
2. After the owner merges it, tag the merge commit on `main`:

   ```bash
   git fetch origin && git switch --detach origin/main
   git tag -a vX.Y.Z -m "agt X.Y.Z" && git push origin vX.Y.Z
   git tag -f vX.Y && git push -f origin vX.Y
   ```

   CI checks that a pushed `vX.Y.Z` tag matches the package version; fix a mismatch with a
   new patch release, never by moving `vX.Y.Z`.
3. Check the install from the moving tag in a clean tool folder:

   ```bash
   UV_TOOL_DIR=$(mktemp -d) UV_TOOL_BIN_DIR=$(mktemp -d) uv tool install \
     "git+https://github.com/Shawniz/agent-team@vX.Y#subdirectory=tools"
   ```
