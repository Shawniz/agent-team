"""issue-lint: check that an issue body meets the team's quality bar.

    issue-lint <N>                         lint issue #N (N or owner/name#N)
    issue-lint <N> --apply                 ... and set or remove its `ready` label
    issue-lint --file body.md [--type bug] lint a draft before posting it
    ... --stage draft                      lighter bar for needs-info issues

Exit 0 = ready. Exit 1 = not ready (each problem printed as FAIL).
Exit 2 = usage or environment error.

Structure is checked here; whether the content is *right* is still a human
(or agent) judgement. Settings come from .agentconfig [issue] and [pr].
"""

from __future__ import annotations

import argparse
import re
from dataclasses import dataclass, field
from pathlib import Path

from agt import config, github, gitutil, issue_ready
from agt.errors import AgtError

# ---------------------------------------------------------------- settings

DEFAULT_VAGUE = [
    "fast",
    "faster",
    "slow",
    "slower",
    "quick",
    "quickly",
    "better",
    "improve",
    "improved",
    "improves",
    "properly",
    "correctly",
    "robust",
    "robustly",
    "user-friendly",
    "intuitive",
    "efficient",
    "efficiently",
    "seamless",
    "seamlessly",
    "easy",
    "easily",
    "simple",
    "simply",
    "appropriate",
    "appropriately",
    "reasonable",
    "reasonably",
    "nice",
    "clean",
    "cleaner",
    "good",
    "optimal",
    "optimise",
    "optimize",
    "etc",
    "and so on",
    "as needed",
    "if needed",
    "should work",
    "handle",
    "handles",
    "handled",
    "various",
    "several",
    "gracefully",
    "smoothly",
]

EMPTY_MARKERS = {"", "_no response_", "n/a", "-"}
NONE_MARKERS = {"none", "none.", "none found", "none found.", "no", "nothing"}

# Always required. The size is usually one line, `Size: ~N lines`, not a section.
COMMON_SECTIONS = ["problem", "acceptance criteria", "size estimate"]
BUG_SECTIONS = ["steps to reproduce", "expected", "actual"]
# Out of scope, Open questions, Evidence and Notes appear only when they have content;
# left empty (an unfilled form field), they are ignored.

# Headings people actually write, mapped to canonical names.
ALIASES = {
    "expected behaviour": "expected",
    "expected behavior": "expected",
    "expected result": "expected",
    "actual behaviour": "actual",
    "actual behavior": "actual",
    "actual result": "actual",
    "reproduction": "steps to reproduce",
    "repro": "steps to reproduce",
    "steps": "steps to reproduce",
    "non-goals": "out of scope",
    "size": "size estimate",
    "estimate": "size estimate",
    "related issues": "notes",
    "related": "notes",
    "assumptions": "notes",
    "questions": "open questions",
}

LIST_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(\[[ xX]\]\s*)?(.*\S)\s*$")
HEADING = re.compile(r"^#{2,3}\s+(.+?)\s*#*\s*$")
SIZE_TOTAL = re.compile(r"(\d+)\s*lines", re.I)  # "~180 lines"
CODE_REF = re.compile(r"[\w./-]+\.\w+:\d+|https?://\S+")
SIZE_LINE = re.compile(r"^\s*\**size(?: estimate)?\s*:\s*\**\s*(.+?)\s*$", re.I)


@dataclass
class Settings:
    max_criteria: int = 5
    max_problem_sentences: int = 3
    max_title: int = 72
    require_gwt: bool = True
    require_evidence: bool = True
    budget: int = 500
    vague: list[str] = field(default_factory=lambda: list(DEFAULT_VAGUE))


def load_settings(cfg_file: Path | None) -> Settings:
    s = Settings()
    if not cfg_file or not cfg_file.is_file():
        return s

    def get(key: str, all_values: bool = False):
        values = config.read(cfg_file, key, all_values=all_values)
        if values is None:
            return None
        return values if all_values else values[-1].strip()

    def as_bool(v: str) -> bool:
        return v.lower() in {"true", "yes", "on", "1"}

    if v := get("issue.maxCriteria"):
        s.max_criteria = int(v)
    if v := get("issue.maxProblemSentences"):
        s.max_problem_sentences = int(v)
    if v := get("issue.maxTitle"):
        s.max_title = int(v)
    if v := get("issue.requireGivenWhenThen"):
        s.require_gwt = as_bool(v)
    if v := get("issue.requireEvidence"):
        s.require_evidence = as_bool(v)
    if v := get("pr.maxLines"):
        s.budget = int(v)
    if extra := get("issue.vagueWord", all_values=True):
        s.vague += [w.lower() for w in extra]
    if allowed := get("issue.allowWord", all_values=True):
        drop = {w.lower() for w in allowed}
        s.vague = [w for w in s.vague if w not in drop]
    return s


# ----------------------------------------------------------------- parsing


def parse_sections(body: str) -> dict[str, str]:
    """Split a markdown body into {canonical heading: text}."""
    sections: dict[str, list[str]] = {}
    current = None
    in_fence = False
    for line in body.splitlines():
        if line.strip().startswith("```"):
            in_fence = not in_fence
        m = None if in_fence else HEADING.match(line)
        size = None if in_fence or m else SIZE_LINE.match(line)
        if size:
            sections["size estimate"] = [size.group(1)]
        elif m:
            name = re.sub(r"[*_`:]", "", m.group(1)).strip().lower()
            name = re.sub(r"\s*\(.*\)$", "", name)
            current = ALIASES.get(name, name)
            sections[current] = []
        elif current is not None:
            sections[current].append(line)
    return {k: "\n".join(v).strip() for k, v in sections.items()}


def list_items(text: str) -> list[tuple[bool, str]]:
    """List items as (checked, text). Plain bullets count as unchecked."""
    items = []
    for line in text.splitlines():
        m = LIST_ITEM.match(line)
        if m:
            box = (m.group(1) or "").strip().lower()
            items.append((box == "[x]", m.group(2).strip()))
    return items


def is_empty(text: str) -> bool:
    return text.strip().lower() in EMPTY_MARKERS


def is_none(text: str) -> bool:
    t = re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", text.strip()).lower()
    return t in NONE_MARKERS


def sentences(text: str) -> int:
    # Ignore code spans and file refs so "foo.py" doesn't count as a sentence end.
    t = re.sub(r"`[^`]*`", "X", text)
    t = re.sub(r"\b(e\.g|i\.e|etc|vs)\.", "X", t, flags=re.I)
    parts = [p for p in re.split(r"[.!?]+(?:\s+|$)", t.strip()) if p.strip()]
    return len(parts)


def vague_hits(text: str, vague: list[str]) -> list[str]:
    plain = re.sub(r"`[^`]*`", " ", text.lower())  # code spans are exact by definition
    hits = []
    for w in vague:
        if re.search(r"(?<![\w-])" + re.escape(w) + r"(?![\w-])", plain):
            hits.append(w)
    return hits


# ------------------------------------------------------------------- rules


def lint(title: str, body: str, kind: str, s: Settings, stage: str = "ready") -> list[str]:
    """stage="ready": the full bar an issue must meet before work-issue builds it.
    stage="draft": the lighter bar for an issue filed as needs-info: problem
    and, for bugs, reproduction are required; anything else present is still
    checked for precision, but open questions are allowed."""
    fails: list[str] = []
    sec = parse_sections(body)
    draft = stage == "draft"

    # Title
    if not title.strip():
        fails.append("title is empty")
    elif len(title) > s.max_title:
        fails.append(f"title is {len(title)} chars (max {s.max_title})")

    # Required sections
    if draft:
        required = ["problem"] + (BUG_SECTIONS if kind == "bug" else [])
    else:
        required = COMMON_SECTIONS + (BUG_SECTIONS if kind == "bug" else [])
    sec = {k: v for k, v in sec.items() if k in required or not is_empty(v)}
    for name in required:
        if name not in sec:
            fails.append(f"missing section: '{name.title()}'")
        elif is_empty(sec[name]):
            fails.append(f"section '{name.title()}' is empty")

    # Problem
    if (p := sec.get("problem")) and not is_empty(p):
        n = sentences(p)
        if n > s.max_problem_sentences:
            fails.append(
                f"Problem is {n} sentences (max {s.max_problem_sentences}); move detail to Evidence"
            )

    # Evidence
    e = sec.get("evidence")
    if not draft and s.require_evidence and e and not is_none(e) and not CODE_REF.search(e):
        fails.append("Evidence has no file:line reference or link")

    # Acceptance criteria
    if (ac := sec.get("acceptance criteria")) is not None and not is_empty(ac):
        items = list_items(ac)
        if not items:
            fails.append("Acceptance criteria has no list items")
        if len(items) > s.max_criteria:
            fails.append(
                f"{len(items)} acceptance criteria (max {s.max_criteria}); split the issue"
            )
        for i, (_, text) in enumerate(items, 1):
            label = f"criterion {i}"
            if s.require_gwt and not (
                re.search(r"\bwhen\b", text, re.I) and re.search(r"\bthen\b", text, re.I)
            ):
                fails.append(f"{label} is not 'Given ..., when ..., then ...': {text!r}")
            if not re.search(r"\d", text):
                hits = vague_hits(text, s.vague)
                if hits:
                    fails.append(
                        f"{label} uses vague wording {hits} with no number to pin it down: {text!r}"
                    )

    # Bug reproduction
    if kind == "bug":
        steps = sec.get("steps to reproduce", "")
        if steps and not is_empty(steps) and not list_items(steps) and "```" not in steps:
            fails.append("Steps to reproduce must be a numbered list or a code block")

    # Open questions block readiness
    if not draft and (oq := sec.get("open questions")) and not is_empty(oq) and not is_none(oq):
        open_items = [t for done, t in list_items(oq) if not done]
        if not list_items(oq):
            fails.append("Open questions must be 'None' or a checklist")
        elif open_items:
            fails.append(
                f"{len(open_items)} open question(s) unresolved; tick them ([x]) once answered: "
                + "; ".join(open_items)
            )

    # Size estimate
    if (sz := sec.get("size estimate")) and not is_empty(sz):
        m = SIZE_TOTAL.search(sz)
        if not m:
            fails.append("Size estimate must state a total like '~180 lines'")
        elif int(m.group(1)) > s.budget:
            fails.append(
                f"Size estimate {m.group(1)} lines is over the {s.budget}-line PR budget; "
                "split the issue"
            )

    return fails


# --------------------------------------------------------------------- CLI


def fetch_issue(gh: github.GitHub, repo: str, number: int) -> tuple[str, str, list[str]]:
    """(title, body, lowercase label names). GitHub failures are exit 2, as gh's were."""
    try:
        issue = gh.get(f"/repos/{repo}/issues/{number}")
    except github.GitHubError as e:
        raise AgtError(str(e), code=2) from e
    if "pull_request" in issue:
        raise AgtError(f"{repo}#{number} is a pull request, not an issue", code=2)
    labels = [label["name"].lower() for label in issue["labels"]]
    return issue["title"], issue["body"] or "", labels


def main(argv: list[str], prog: str = "issue-lint") -> int:
    ap = argparse.ArgumentParser(
        prog=prog, description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("number", nargs="?", help="issue number")
    ap.add_argument("--file", help="lint a local markdown draft instead")
    ap.add_argument(
        "--title", default=None, help="title for --file mode (default: first '# ' line)"
    )
    ap.add_argument("--type", choices=["bug", "feature"], help="override bug/feature detection")
    ap.add_argument(
        "--stage",
        choices=["ready", "draft"],
        default="ready",
        help="ready: full bar (default). draft: first-version bar used by draft-issue",
    )
    ap.add_argument(
        "--apply",
        action="store_true",
        help="record the result on the issue: the ready label and one lint comment",
    )
    args = ap.parse_args(argv)

    if bool(args.number) == bool(args.file):
        ap.error("give exactly one of: an issue number, or --file")
    if args.apply and not args.number:
        ap.error("--apply needs an issue number")
    if args.apply and args.stage != "ready":
        ap.error("--apply checks the ready bar; leave out --stage")

    labels: list[str] = []
    if args.file:
        body = Path(args.file).read_text()
        title = args.title
        if title is None:
            m = re.search(r"^#\s+(.+)$", body, re.M)
            title = m.group(1).strip() if m else ""
    else:
        repo, number = gitutil.issue_ref(args.number)
        gh = github.GitHub(github.token())
        title, body, labels = fetch_issue(gh, repo, number)

    if args.type:
        kind = args.type
    elif "bug" in labels or "steps to reproduce" in parse_sections(body):
        kind = "bug"
    else:
        kind = "feature"

    fails = lint(title, body, kind, load_settings(config.find_config()), stage=args.stage)
    where = args.file or (args.number if "#" in args.number else f"#{args.number}")
    if fails:
        print(f"{where} ({kind}): NOT READY")
        for f in fails:
            print(f"FAIL: {f}")
    else:
        print(f"{where} ({kind}): OK")
    if args.apply:
        issue_ready.apply(gh, repo, number, labels, fails)
    return 1 if fails else 0
