# Owner (the human)

Receives reviewed, verified PRs ready for a merge decision, and decides what only the owner
can. Nothing else by default.

## Decides

- **Merges.** The owner is the only one who merges; the repo's rulesets enforce it.
- **Escalations** from the lead: decisions that meet an escalation test (`lead.md`). The
  answer is a comment on the item, or removing `needs-owner`.
- **Changes to a handed-off PR:** the handoff lists the reviewer's open suggestions. A reply
  on one, or any comment or review on the PR, sends it back to the engineer through the lead;
  merging leaves them.
- **Draft-only mode:** the owner can tell the lead to draft issues without filing them.

## Doesn't

Approve routine plans, review code, or arbitrate ordinary disagreements: those belong to the
lead, engineers and reviewer. Moving merge rights to the lead (or auto-merge) later is a
change to this file and the rulesets, not to any workflow.
