"""The one exception type for user-facing failures."""

from __future__ import annotations


class AgtError(Exception):
    """A failure to report as `error: <message>` on stderr, exiting with `code`."""

    def __init__(self, message: str, code: int = 1) -> None:
        super().__init__(message)
        self.code = code
