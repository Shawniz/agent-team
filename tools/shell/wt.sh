# Source this from your shell config:  . /path/to/agent-tools/shell/wt.sh
# These are functions, not scripts, because they need to cd your shell.

# wt <branch>: new branch + worktree next to the main checkout, then start Claude.
#   wt issue-123-fix-login
wt() {
  [ -n "${1:-}" ] || { echo "usage: wt <branch>"; return 1; }
  local main dir
  main=$(git worktree list --porcelain | awk '/^worktree /{sub(/^worktree /,""); print; exit}')
  dir="$(dirname "$main")/$(basename "$main")-${1//\//-}"
  git -C "$main" worktree add "$dir" -b "$1" && cd "$dir" && claude
}

# wt-resume <branch>: worktree for an existing branch (PR feedback, async resume).
wt-resume() {
  [ -n "${1:-}" ] || { echo "usage: wt-resume <branch>"; return 1; }
  local main dir
  main=$(git worktree list --porcelain | awk '/^worktree /{sub(/^worktree /,""); print; exit}')
  dir="$(dirname "$main")/$(basename "$main")-${1//\//-}"
  git -C "$main" fetch origin "$1" 2>/dev/null
  if [ -d "$dir" ]; then cd "$dir" && claude; return; fi
  git -C "$main" worktree add "$dir" "$1" && cd "$dir" && claude
}
