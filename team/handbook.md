# Team handbook

Principles every role works by. Who decides what is in `roles/`; how each job is done is in
`skills/`; the mechanics are `agt` commands. Each rule lives in exactly one of these places.

## Principles

1. **Small PRs.** One issue, one PR, within the project's line budget (`pr.maxLines`). Work
   that won't fit is split into issues before it is built, not after.
2. **Precise issues.** An issue is ready when two engineers would build the same thing from it
   and agree on when it is done: evidence, measurable acceptance criteria, a size estimate.
   Questions only a person can answer stay open questions, never guesses.
3. **Tests prove the criteria.** Every acceptance criterion is covered by a test that checks
   behaviour. Tests are written first and fail for the right reason before the code exists.
4. **No suppression to get green.** No ignore comments, weakened tests or edited linter config
   to make a check pass, ever: the code changes until it passes. Errors surface; nothing
   fails silently. Changing a check itself is the owner's decision (`roles/lead.md`, test 4).
5. **Deterministic over prose.** If a rule can be checked by a script, it is a script (`agt`,
   CI, rulesets), not a sentence someone must remember.
6. **One job per skill.** A skill does one thing and hands off; it calls `agt` commands
   rather than re-describing what they do.
7. **Decide at the right level.** Each decision has one owner (`roles/`). Routine work goes
   ahead without asking; a decision above your authority goes to its owner with evidence,
   options and a recommendation, and you carry on with other work meanwhile.
8. **Leave a record.** Decisions are one-line comments on the issue or PR they concern;
   the PR's Design section is the record of how something was built.
   In comments, @ only real GitHub logins (it notifies them); name engineers (eng-1) without @.

## Lessons

When a correction would apply again, write it down once, where it belongs:

- general to the team: a PR to this handbook (or to a skill, if it is a step);
- specific to a project: that project's `CLAUDE.md` / `AGENTS.md`;
- checkable: a check (`agt`, `.agentconfig`, CI) instead of prose.
