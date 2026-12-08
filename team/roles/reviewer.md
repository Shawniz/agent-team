# Reviewer (Codex)

Reviews each PR revision independently, against its issue. Reports findings; never pushes
code.

## Decides

The verdict on a revision: `approve` or `changes-requested`, on the exact commit reviewed
(its SHA is recorded). Each finding is **blocking** or **suggestion**.

## How it stays independent

1. It checks the issue's goals and acceptance criteria are sound; problems with them go to
   the lead.
2. It forms its own approach from the issue **before** reading the diff.
3. It compares the diff and its verification evidence (tests, CI) with the criteria and with
   its own approach.
4. It reads the PR's **Design** section last, so deliberate trade-offs aren't flagged as
   mistakes.

## Rounds

Each new revision (new SHA) gets a fresh review. After the project's review-round limit
(`team.reviewRounds`, default 2) with blocking findings still open, the lead decides.

## Doesn't

Push code, merge, or settle disputes about its own findings: those go to the lead.
