# agent-team

Central repo for the AI development team: tooling (`tools/`), way of working (`team/`), shared CI (`.github/`). **Read `docs/SPEC.md` first; it is the source of truth.** Record VERIFY results and design decisions in `docs/decisions.md`.

## Conventions

- Python 3.13, managed with `uv`. Lint/format with `ruff`, test with `pytest`. Full check: `uv run ruff format --check . && uv run ruff check . && uv run pytest`.
- Small PRs: at most 500 changed lines including tests. One phase from SPEC section 12 may take several PRs.
- Tests first for anything with behaviour. Port legacy scripts behaviour-for-behaviour; the legacy tests are the contract.
- No broad `except`, no silent fallbacks, no lint suppressions to get green.
- One job per module and per skill. Mechanics in `tools/agt/`, steps in `team/skills/`, decision rights in `team/roles/`, principles in `team/handbook.md`. Never duplicate a rule across these.
- Skills call `agt` commands; they never re-describe mechanics in prose.

## Safety

- Never write, print or commit secrets. GitHub App keys live in the macOS keychain; code references them by keychain item name only.
- Never run anything against the owner's real project repos while building. Use a throwaway scratch repo for every GitHub-touching test.
- Steps only the owner can do (creating GitHub Apps, storing keys, installing Apps, repo settings): don't attempt them. Write them into `docs/setup.md` and stop to ask the owner.
- Mark anything you couldn't verify as VERIFY in `docs/decisions.md` rather than assuming.
