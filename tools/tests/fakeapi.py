"""A local fake of the GitHub REST API for tests: queued replies per route, requests recorded."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


@dataclass
class Reply:
    status: int = 200
    body: object = None
    headers: dict[str, str] = field(default_factory=dict)


@dataclass
class FakeAPI:
    """Serves queued replies per "METHOD /path" and records every request it receives."""

    url: str
    replies: dict[str, list[Reply]] = field(default_factory=dict)
    requests: list[dict] = field(default_factory=list)

    def on(self, route: str, *replies: Reply) -> None:
        self.replies.setdefault(route, []).extend(replies)


@contextmanager
def serve() -> Iterator[FakeAPI]:
    fake = FakeAPI(url="")

    class Handler(BaseHTTPRequestHandler):
        def _serve(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length).decode() if length else None
            fake.requests.append(
                {
                    "route": f"{self.command} {self.path}",
                    "headers": {k.lower(): v for k, v in self.headers.items()},
                    "body": json.loads(body) if body else None,
                }
            )
            queue = fake.replies.get(f"{self.command} {self.path}")
            reply = queue.pop(0) if queue else Reply(404, {"message": "Not Found"})
            data = b"" if reply.body is None else json.dumps(reply.body).encode()
            self.send_response(reply.status)
            for k, v in reply.headers.items():
                self.send_header(k, v.replace("{url}", fake.url))
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = do_PATCH = do_PUT = do_DELETE = _serve

        def log_message(self, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    fake.url = f"http://127.0.0.1:{server.server_port}"
    thread = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
    thread.start()
    yield fake
    server.shutdown()
