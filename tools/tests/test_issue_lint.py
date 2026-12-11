"""The legacy issue-lint tests: the contract for agt.issue_lint (moved from tools/legacy)."""

import unittest

from agt import issue_lint as il

GOOD_FEATURE = """\
## Problem
Exports time out for accounts with more than 10k rows. Users get a blank file.

## Evidence
- `src/export/csv.py:88` loads all rows into memory before writing.
- Sentry issue https://sentry.example/issues/123

## Acceptance criteria
- [ ] Given an account with 50,000 rows, when the user exports CSV, \
then the file downloads within 30 s.
- [ ] Given an export fails midway, when the user retries, \
then a new file is generated from scratch.

## Out of scope
XLSX exports.

## Assumptions
- 50,000 rows is the largest account today (from the admin dashboard).

## Open questions
- [x] Is streaming acceptable for the API client? Yes, confirmed by @sam.

## Size estimate
~220 lines (tests included): csv.py 90, views.py 30, tests 100.

## Related
None found.
"""

GOOD_BUG = """\
## Problem
Saving a profile with an emoji in the name returns a 500.

## Evidence
`app/profile/models.py:41` encodes the name as latin-1.

## Steps to reproduce
1. Log in as any user.
2. Set the display name to `Ana 🚀`.
3. Click Save.

## Expected
Profile saves and shows the new name.

## Actual
HTTP 500, `UnicodeEncodeError` in the log.

## Acceptance criteria
- [ ] Given a display name containing emoji, when the user saves, \
then the name is stored and shown unchanged.

## Out of scope
None

## Assumptions
None

## Open questions
None

## Size estimate
~40 lines

## Related
#88 (same encoder, different field)
"""

CORE_BUG = """\
## Problem
Saving a profile with an emoji in the name returns a 500.

## Steps to reproduce
1. Set the display name to `Ana 🚀`.
2. Click Save.

## Expected
Profile saves and shows the new name.

## Actual
HTTP 500, `UnicodeEncodeError` in the log.

## Acceptance criteria
- [ ] Given a display name containing emoji, when the user saves, \
then the name is stored and shown unchanged.

Size: ~40 lines (tests included)
"""

S = il.Settings()


class Ready(unittest.TestCase):
    def test_good_feature_passes(self):
        self.assertEqual(
            il.lint("CSV export times out above 10k rows", GOOD_FEATURE, "feature", S), []
        )

    def test_good_bug_passes(self):
        self.assertEqual(il.lint("Profile save 500s on emoji names", GOOD_BUG, "bug", S), [])

    def test_form_style_h3_headings_and_aliases(self):
        body = GOOD_BUG.replace("## ", "### ").replace("### Expected", "### Expected behaviour")
        self.assertEqual(il.lint("Profile save 500s on emoji names", body, "bug", S), [])


class Structure(unittest.TestCase):
    def test_missing_section(self):
        body = GOOD_FEATURE.replace("## Acceptance criteria", "## Ideas")
        self.assertIn("missing section: 'Acceptance Criteria'", il.lint("t", body, "feature", S))

    def test_only_the_core_is_required(self):
        self.assertEqual(il.lint("Profile save 500s on emoji names", CORE_BUG, "bug", S), [])
        feature = CORE_BUG.split("## Steps")[0] + CORE_BUG[CORE_BUG.index("## Acceptance") :]
        self.assertEqual(il.lint("t", feature, "feature", S), [])

    def test_size_is_required(self):
        body = CORE_BUG.replace("Size: ~40 lines (tests included)\n", "")
        self.assertIn("missing section: 'Size Estimate'", il.lint("t", body, "bug", S))

    def test_empty_optional_form_fields_are_ignored(self):
        body = GOOD_FEATURE.replace("XLSX exports.", "_No response_")
        self.assertEqual(il.lint("t", body, "feature", S), [])

    def test_an_empty_required_section_fails(self):
        body = CORE_BUG.replace("HTTP 500, `UnicodeEncodeError` in the log.", "_No response_")
        self.assertIn("section 'Actual' is empty", il.lint("t", body, "bug", S))

    def test_bug_needs_repro_sections(self):
        fails = il.lint("t", GOOD_FEATURE, "bug", S)
        for name in ("Steps To Reproduce", "Expected", "Actual"):
            self.assertIn(f"missing section: '{name}'", fails)

    def test_repro_must_be_list(self):
        body = GOOD_BUG.replace(
            "1. Log in as any user.\n2. Set the display name to `Ana 🚀`.\n3. Click Save.",
            "Just try saving it.",
        )
        self.assertTrue(any("numbered list" in f for f in il.lint("t", body, "bug", S)))

    def test_long_title(self):
        self.assertTrue(any("title is" in f for f in il.lint("x" * 80, GOOD_FEATURE, "feature", S)))

    def test_long_problem(self):
        body = GOOD_FEATURE.replace(
            "Users get a blank file.", "Users get a blank file. It is bad. Very bad."
        )
        self.assertTrue(
            any("Problem is 4 sentences" in f for f in il.lint("t", body, "feature", S))
        )

    def test_headings_inside_code_fence_ignored(self):
        body = GOOD_FEATURE.replace("XLSX exports.", "XLSX exports.\n```\n## Problem\n```")
        self.assertEqual(il.lint("t", body, "feature", S), [])


class Precision(unittest.TestCase):
    def test_evidence_needs_reference(self):
        body = GOOD_BUG.replace("`app/profile/models.py:41` encodes", "The model encodes")
        self.assertIn("Evidence has no file:line reference or link", il.lint("t", body, "bug", S))

    def test_criterion_not_gwt(self):
        body = GOOD_BUG.replace(
            "- [ ] Given a display name containing emoji, when the user saves, "
            "then the name is stored and shown unchanged.",
            "- [ ] Emoji names are saved.",
        )
        self.assertTrue(any("not 'Given" in f for f in il.lint("t", body, "bug", S)))

    def test_vague_word_without_number(self):
        body = GOOD_BUG.replace(
            "then the name is stored and shown unchanged", "then it is handled properly"
        )
        fails = il.lint("t", body, "bug", S)
        self.assertTrue(
            any(
                "vague wording ['properly', 'handled']" in f
                or "vague wording ['handled', 'properly']" in f
                or ("vague" in f and "properly" in f)
                for f in fails
            )
        )

    def test_vague_word_ok_with_number(self):
        # "fast" pinned down by a number is fine.
        body = GOOD_BUG.replace(
            "then the name is stored and shown unchanged", "then the save is fast: under 200 ms"
        )
        self.assertEqual(il.lint("t", body, "bug", S), [])

    def test_vague_word_inside_code_ignored(self):
        body = GOOD_BUG.replace(
            "then the name is stored and shown unchanged", "then `handle_save()` returns the name"
        )
        self.assertEqual(il.lint("t", body, "bug", S), [])

    def test_too_many_criteria(self):
        line = "- [ ] Given a, when b, then c.\n"
        body = GOOD_BUG.replace("## Out of scope", line * 6 + "\n## Out of scope")
        self.assertTrue(
            any("7 acceptance criteria (max 5)" in f for f in il.lint("t", body, "bug", S))
        )


class Readiness(unittest.TestCase):
    def test_open_question_blocks(self):
        body = GOOD_FEATURE.replace("- [x] Is streaming", "- [ ] Is streaming")
        self.assertTrue(
            any("1 open question(s) unresolved" in f for f in il.lint("t", body, "feature", S))
        )

    def test_plain_bullet_question_counts_as_open(self):
        body = GOOD_FEATURE.replace("- [x] Is streaming", "- Is streaming")
        self.assertTrue(any("unresolved" in f for f in il.lint("t", body, "feature", S)))

    def test_size_needs_number(self):
        body = GOOD_BUG.replace("~40 lines", "small")
        self.assertTrue(any("~180 lines" in f for f in il.lint("t", body, "bug", S)))

    def test_size_line_is_the_size_estimate(self):
        for line in ("Size: ~40 lines", "**Size:** ~40 lines", "Size estimate: ~40 lines"):
            body = f"## Problem\nX is broken.\n\n{line}\n"
            self.assertEqual(il.parse_sections(body)["size estimate"], "~40 lines")
            self.assertEqual(il.parse_sections(body)["problem"], "X is broken.")
        fenced = "## Problem\nX.\n```\nSize: ~40 lines\n```\n"
        self.assertNotIn("size estimate", il.parse_sections(fenced))

    def test_size_line_over_budget(self):
        body = CORE_BUG.replace("~40 lines", "~650 lines")
        self.assertTrue(any("over the 500-line" in f for f in il.lint("t", body, "bug", S)))

    def test_size_over_budget(self):
        body = GOOD_BUG.replace("~40 lines", "~650 lines")
        self.assertTrue(any("over the 500-line" in f for f in il.lint("t", body, "bug", S)))


class Settings(unittest.TestCase):
    def test_allow_and_extra_words(self):
        s = il.Settings()
        s.vague = [w for w in s.vague if w != "properly"] + ["synergy"]
        ok = GOOD_BUG.replace(
            "then the name is stored and shown unchanged", "then it is stored properly"
        )
        self.assertEqual(il.lint("t", ok, "bug", s), [])
        bad = GOOD_BUG.replace(
            "then the name is stored and shown unchanged", "then synergy is achieved"
        )
        self.assertTrue(any("synergy" in f for f in il.lint("t", bad, "bug", s)))

    def test_evidence_can_be_switched_off(self):
        s = il.Settings(require_evidence=False)
        body = GOOD_BUG.replace(
            "## Evidence\n`app/profile/models.py:41` encodes the name as latin-1.\n\n", ""
        )
        self.assertEqual(il.lint("t", body, "bug", s), [])


DRAFT_FEATURE = """\
## Problem
Admins can't see who changed a user's role.

## Evidence
Asked for by the support team in the weekly review.

## Open questions
- [ ] Do we need history older than 90 days?
"""


class DraftStage(unittest.TestCase):
    def test_minimal_feature_draft_passes(self):
        self.assertEqual(
            il.lint(
                "Show role change history to admins", DRAFT_FEATURE, "feature", S, stage="draft"
            ),
            [],
        )

    def test_same_draft_is_not_ready(self):
        fails = il.lint("Show role change history to admins", DRAFT_FEATURE, "feature", S)
        self.assertTrue(any("missing section: 'Acceptance Criteria'" in f for f in fails))
        self.assertTrue(any("unresolved" in f for f in fails))

    def test_bug_draft_needs_repro(self):
        body = "## Problem\nSave fails on emoji names.\n"
        fails = il.lint("Profile save 500s on emoji names", body, "bug", S, stage="draft")
        self.assertIn("missing section: 'Steps To Reproduce'", fails)

    def test_draft_still_checks_criteria_present(self):
        body = DRAFT_FEATURE + "\n## Acceptance criteria\n- [ ] History is shown properly.\n"
        fails = il.lint("t", body, "feature", S, stage="draft")
        self.assertTrue(any("not 'Given" in f for f in fails))
        self.assertTrue(any("vague" in f for f in fails))

    def test_draft_still_checks_problem_length_and_size(self):
        body = DRAFT_FEATURE.replace("role.", "role. A. B. C.") + "\n## Size estimate\n~900 lines\n"
        fails = il.lint("t", body, "feature", S, stage="draft")
        self.assertTrue(any("Problem is" in f for f in fails))
        self.assertTrue(any("over the 500-line" in f for f in fails))

    def test_draft_ignores_empty_optional_form_fields(self):
        body = DRAFT_FEATURE + "\n### Out of scope\n\n_No response_\n"
        self.assertEqual(il.lint("t", body, "feature", S, stage="draft"), [])


if __name__ == "__main__":
    unittest.main()
