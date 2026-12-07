# Owner setup

Steps only the owner can do. Claude writes them here and stops to ask; it never attempts them.

## Phase 1

- [x] Create the private GitHub repo for this project (`agent-team`).
- [ ] Install bash 4+ so the legacy scripts can run for parity checks: `brew install bash`.
      (macOS ships bash 3.2; legacy `pr-size` and `wt-done` use `mapfile`.)
- [ ] Recommended: protect `main` with a ruleset: require a pull request and the `ci` checks
      (`check`) before merging.
