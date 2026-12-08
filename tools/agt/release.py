"""release: remove an issue's claim. The claim lock lives in agt.claim (SPEC 7.2)."""

from agt.claim import release_main as main

__all__ = ["main"]
