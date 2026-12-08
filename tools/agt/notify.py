"""Get the owner's attention on this Mac: a notification banner.

The title and message go to osascript as arguments, never into the script text, so nothing
in them can run as AppleScript.
"""

from __future__ import annotations

import subprocess

from agt.errors import AgtError

SCRIPT = (
    "on run argv",
    "display notification (item 2 of argv) with title (item 1 of argv)",
    "end run",
)


def banner(title: str, message: str) -> None:
    cmd = ["osascript"]
    for line in SCRIPT:
        cmd += ["-e", line]
    try:
        r = subprocess.run([*cmd, title, message], capture_output=True, text=True, check=False)
    except FileNotFoundError as e:
        raise AgtError("notification failed: osascript not found (macOS only)") from e
    if r.returncode != 0:
        raise AgtError(f"notification failed: {r.stderr.strip()}")
