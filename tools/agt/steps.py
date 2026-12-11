"""How setup's steps report: what they did (agt setup), or what they would do (agt doctor)."""

from __future__ import annotations

# state -> what setup prints / what doctor prints
DONE = {
    "created": "created",
    "updated": "updated",
    "unchanged": "unchanged",
    "kept": "exists, left as is",
    "blocked": "blocked by the branch rules; update it in a PR (agt setup --files)",
}
CHECK = {"created": "missing", "updated": "differs", "unchanged": "ok", "kept": "ok"}


def report(what: str, state: str, apply: bool) -> bool:
    """Print `<what>: <state>`; False if a check found something setup would change."""
    print(f"{what}: {(DONE if apply else CHECK)[state]}")
    return state != "blocked" and (apply or state in ("unchanged", "kept"))
