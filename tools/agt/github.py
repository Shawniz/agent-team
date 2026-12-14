"""The one GitHub REST client (SPEC 5.4). Every agt call to GitHub goes through here.

- GETs are conditional: the ETag of each URL is remembered and sent as If-None-Match; a
  304 returns the remembered body (and does not count against the rate limit).
- With `etag_file`, the ETag cache is loaded from that file and written back by
  `save_etags()`, so a restarted watcher's first poll is conditional too.
- Rate limits are respected: when the quota is exhausted the next request waits for the
  reset; rate-limited responses are retried after Retry-After, the reset time, or an
  exponential backoff (secondary limits), at most MAX_RETRIES times.

The token is never printed. Phase 2 uses the owner's token (GH_TOKEN, GITHUB_TOKEN or
`gh auth token`); role identities (GitHub Apps) come later.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from email.message import Message
from pathlib import Path

from agt.errors import AgtError

API_URL = "https://api.github.com"
API_VERSION = "2022-11-28"
MAX_RETRIES = 3
SECONDARY_BACKOFF = 60.0  # GitHub: wait at least a minute when no other hint is given
TIMEOUT = 30


class GitHubError(AgtError):
    def __init__(self, message: str, status: int) -> None:
        super().__init__(message)
        self.status = status


@dataclass
class Response:
    status: int
    headers: Message
    data: object


def token() -> str:
    """The token to call GitHub with: GH_TOKEN, GITHUB_TOKEN, or the gh CLI's."""
    for var in ("GH_TOKEN", "GITHUB_TOKEN"):
        if value := os.environ.get(var):
            return value
    try:
        r = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, check=False)
    except FileNotFoundError:
        r = None
    if r is None or r.returncode != 0 or not r.stdout.strip():
        raise AgtError("no GitHub token: set GH_TOKEN or run `gh auth login`")
    return r.stdout.strip()


class GitHub:
    def __init__(
        self,
        auth_token: str,
        *,
        api_url: str = API_URL,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.time,
        etag_file: Path | None = None,
    ) -> None:
        self._token = auth_token
        self._api_url = api_url.rstrip("/")
        self._sleep = sleep
        self._clock = clock
        self._etag_file = etag_file
        self._etags: dict[str, tuple[str, object]] = {}  # url -> (etag, body)
        if etag_file is not None and etag_file.exists():
            self._etags = _load_etags(etag_file)
        self._remaining: int | None = None
        self._reset: float = 0.0

    def set_token(self, auth_token: str) -> None:
        """Use a fresh token from now on (installation tokens expire after an hour)."""
        self._token = auth_token

    def save_etags(self) -> None:
        """Write the ETag cache to `etag_file` (atomically)."""
        assert self._etag_file is not None, "client has no etag_file"
        self._etag_file.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            "w", dir=self._etag_file.parent, suffix=".tmp", delete=False
        ) as f:
            json.dump(self._etags, f)
        Path(f.name).replace(self._etag_file)

    # ------------------------------------------------------------------ verbs

    def get(self, path: str) -> object:
        return self.request("GET", path).data

    def post(self, path: str, body: object) -> object:
        return self.request("POST", path, body).data

    def patch(self, path: str, body: object) -> object:
        return self.request("PATCH", path, body).data

    def put(self, path: str, body: object) -> object:
        return self.request("PUT", path, body).data

    def delete(self, path: str) -> object:
        return self.request("DELETE", path).data

    def graphql(self, query: str, variables: dict) -> object:
        """The `data` of a GraphQL query; its errors (sent with a 200) raise GitHubError."""
        reply = self.post("/graphql", {"query": query, "variables": variables})
        if errors := reply.get("errors"):
            messages = "; ".join(e["message"] for e in errors)
            raise GitHubError(f"GitHub GraphQL: {messages}", 200)
        return reply["data"]

    def paginate(self, path: str) -> list:
        """All items of a list endpoint, following Link rel="next"."""
        url: str | None = f"{path}{'&' if '?' in path else '?'}per_page=100"
        items: list = []
        while url:
            response = self.request("GET", url)
            items.extend(response.data or [])
            url = _next_link(response.headers.get("Link", ""))
        return items

    # --------------------------------------------------------------- request

    def request(self, method: str, path: str, body: object = None) -> Response:
        url = path if path.startswith("http") else f"{self._api_url}{path}"
        for attempt in range(MAX_RETRIES + 1):
            self._wait_for_quota()
            status, headers, raw = self._send(method, url, body)
            self._note_quota(headers)
            if status == 304 and url in self._etags:
                return Response(200, headers, self._etags[url][1])
            data = json.loads(raw) if raw else None
            if status < 300:
                if method == "GET" and (etag := headers.get("ETag")):
                    self._etags[url] = (etag, data)
                return Response(status, headers, data)
            message = data.get("message", "") if isinstance(data, dict) else ""
            wait = self._retry_wait(status, headers, message, attempt)
            if wait is None or attempt == MAX_RETRIES:
                raise GitHubError(f"GitHub {method} {path}: {status} {message}".rstrip(), status)
            self._sleep(wait)
            self._remaining = None  # we waited for this limit; don't wait again
        raise AssertionError("unreachable")

    def _send(self, method: str, url: str, body: object) -> tuple[int, Message, bytes]:
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": API_VERSION,
            "User-Agent": "agt",
        }
        if method == "GET" and url in self._etags:
            headers["If-None-Match"] = self._etags[url][0]
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                return resp.status, resp.headers, resp.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()
        except urllib.error.URLError as e:
            raise GitHubError(f"cannot reach GitHub ({url}): {e.reason}", 0) from e

    # ----------------------------------------------------------- rate limits

    def _note_quota(self, headers: Message) -> None:
        if (remaining := headers.get("X-RateLimit-Remaining")) is not None:
            self._remaining = int(remaining)
            self._reset = float(headers.get("X-RateLimit-Reset", "0"))

    def _wait_for_quota(self) -> None:
        if self._remaining == 0 and self._reset > self._clock():
            self._sleep(self._reset - self._clock() + 1)
            self._remaining = None

    def _retry_wait(
        self, status: int, headers: Message, message: str, attempt: int
    ) -> float | None:
        """Seconds to wait before retrying a rate-limited response; None if not rate-limited."""
        if status not in (403, 429):
            return None
        if retry_after := headers.get("Retry-After"):
            return float(retry_after)
        if headers.get("X-RateLimit-Remaining") == "0":
            return max(float(headers.get("X-RateLimit-Reset", "0")) - self._clock(), 0) + 1
        if status == 429 or "rate limit" in message.lower():
            return SECONDARY_BACKOFF * 2**attempt
        return None


def _load_etags(file: Path) -> dict[str, tuple[str, object]]:
    try:
        data = json.loads(file.read_text())
        if not isinstance(data, dict):
            raise ValueError("not a JSON object")
        return {url: (etag, body) for url, (etag, body) in data.items()}
    except (ValueError, TypeError) as e:
        raise AgtError(f"unreadable ETag cache {file}: {e}; delete it") from e


def _next_link(link: str) -> str | None:
    for part in link.split(","):
        if 'rel="next"' in part:
            return part[part.index("<") + 1 : part.index(">")]
    return None
