"""version-check: fail if the installed agt doesn't match .agentconfig agt.version.

A pin `X.Y` accepts any installed X.Y.*; a pin `X.Y.Z` must match exactly. Every other
command runs this check first in a project that pins a version (SPEC 2, 5.2).
"""

from __future__ import annotations

import argparse
import re
from importlib.metadata import version

from agt import config
from agt.errors import AgtError

REPO_URL = "https://github.com/Shawniz/agent-team"
PIN = re.compile(r"\d+\.\d+(\.\d+)?")


def installed() -> str:
    return version("agt")


def check(*, required: bool) -> str | None:
    """Raise AgtError on a mismatch and return the pin. Without a pin: raise if required."""
    file = config.find_config()
    values = config.read(file, "agt.version") if file else None
    if values is None:
        if not required:
            return None
        if file is None:
            raise AgtError("no .agentconfig: this is not an agt project")
        example = ".".join(installed().split(".")[:2])
        raise AgtError(f".agentconfig has no agt.version; pin one (e.g. [agt] version = {example})")

    pin = values[-1].strip()
    if not PIN.fullmatch(pin):
        raise AgtError(f"agt.version = {pin} in .agentconfig is not X.Y or X.Y.Z")
    if not matches(pin):
        raise AgtError(
            f"agt {installed()} is installed but .agentconfig pins agt.version = {pin}; install "
            f'it: uv tool install --force "git+{REPO_URL}@v{pin}#subdirectory=tools"'
        )
    return pin


def matches(pin: str) -> bool:
    """A pin X.Y accepts any installed X.Y.*; X.Y.Z must match exactly."""
    return installed().split(".")[: pin.count(".") + 1] == pin.split(".")


def main(argv: list[str], prog: str = "agt version-check") -> int:
    argparse.ArgumentParser(prog=prog, description=__doc__.splitlines()[0]).parse_args(argv)
    pin = check(required=True)
    print(f"OK: agt {installed()} matches agt.version = {pin}")
    return 0
