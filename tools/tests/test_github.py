"""agt.github: the one GitHub client (SPEC 5.4), tested against a local fake API server."""

from __future__ import annotations

import pytest
from fakeapi import Reply

from agt import github
from agt.errors import AgtError


@pytest.fixture
def waits() -> list[float]:
    return []


@pytest.fixture
def gh(api, waits) -> github.GitHub:
    return github.GitHub("secret-token", api_url=api.url, sleep=waits.append, clock=lambda: 1000.0)


def test_sends_auth_and_api_headers(api, gh):
    api.on("GET /repos/o/r", Reply(body={"name": "r"}))
    assert gh.get("/repos/o/r") == {"name": "r"}
    headers = api.requests[0]["headers"]
    assert headers["authorization"] == "Bearer secret-token"
    assert headers["accept"] == "application/vnd.github+json"
    assert headers["x-github-api-version"] == github.API_VERSION


def test_second_get_is_conditional_and_304_returns_the_cached_body(api, gh):
    api.on(
        "GET /repos/o/r/labels",
        Reply(body=[{"name": "ready"}], headers={"ETag": 'W/"v1"'}),
        Reply(status=304),
    )
    assert gh.get("/repos/o/r/labels") == [{"name": "ready"}]
    assert gh.get("/repos/o/r/labels") == [{"name": "ready"}]
    assert "if-none-match" not in api.requests[0]["headers"]
    assert api.requests[1]["headers"]["if-none-match"] == 'W/"v1"'


def test_changed_resource_replaces_the_cache(api, gh):
    api.on(
        "GET /x",
        Reply(body={"v": 1}, headers={"ETag": '"a"'}),
        Reply(body={"v": 2}, headers={"ETag": '"b"'}),
        Reply(status=304),
    )
    assert [gh.get("/x"), gh.get("/x"), gh.get("/x")] == [{"v": 1}, {"v": 2}, {"v": 2}]
    assert api.requests[2]["headers"]["if-none-match"] == '"b"'


def test_write_methods_send_json(api, gh):
    api.on("POST /repos/o/r/labels", Reply(201, {"name": "ready"}))
    api.on("DELETE /repos/o/r/labels/old", Reply(204))
    assert gh.post("/repos/o/r/labels", {"name": "ready"}) == {"name": "ready"}
    assert gh.delete("/repos/o/r/labels/old") is None
    assert api.requests[0]["body"] == {"name": "ready"}
    assert api.requests[0]["headers"]["content-type"] == "application/json"


def test_paginate_follows_link_headers(api, gh):
    api.on(
        "GET /repos/o/r/labels?per_page=100",
        Reply(
            body=[1, 2],
            headers={"Link": '<{url}/repos/o/r/labels?per_page=100&page=2>; rel="next"'},
        ),
    )
    api.on("GET /repos/o/r/labels?per_page=100&page=2", Reply(body=[3]))
    assert gh.paginate("/repos/o/r/labels") == [1, 2, 3]


def test_error_status_raises_with_githubs_message(api, gh):
    api.on("GET /repos/o/missing", Reply(404, {"message": "Not Found"}))
    with pytest.raises(github.GitHubError) as exc:
        gh.get("/repos/o/missing")
    assert exc.value.status == 404
    assert str(exc.value) == "GitHub GET /repos/o/missing: 404 Not Found"
    assert isinstance(exc.value, AgtError)


def test_secondary_rate_limit_waits_for_retry_after_then_retries(api, gh, waits):
    api.on(
        "GET /x",
        Reply(403, {"message": "secondary rate limit"}, {"Retry-After": "7"}),
        Reply(body={"ok": True}),
    )
    assert gh.get("/x") == {"ok": True}
    assert waits == [7.0]


def test_primary_rate_limit_waits_until_reset(api, gh, waits):
    limited = {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1030"}
    api.on("GET /x", Reply(429, {"message": "rate limit"}, limited), Reply(body={"ok": True}))
    assert gh.get("/x") == {"ok": True}
    assert waits == [31.0]  # reset is at 1030, the clock says 1000; one second of slack


def test_secondary_limit_without_hints_backs_off_exponentially(api, gh, waits):
    limited = Reply(403, {"message": "You have exceeded a secondary rate limit"})
    api.on("GET /x", limited, limited, Reply(body={"ok": True}))
    assert gh.get("/x") == {"ok": True}
    assert waits == [60.0, 120.0]


def test_gives_up_after_max_retries(api, gh, waits):
    api.on("GET /x", *[Reply(429, {"message": "slow down"}, {"Retry-After": "1"})] * 4)
    with pytest.raises(github.GitHubError, match="429 slow down"):
        gh.get("/x")
    assert len(waits) == github.MAX_RETRIES


def test_plain_403_is_not_retried(api, gh, waits):
    api.on("GET /x", Reply(403, {"message": "Resource not accessible by integration"}))
    with pytest.raises(github.GitHubError, match="403"):
        gh.get("/x")
    assert waits == []


def test_exhausted_quota_waits_before_the_next_request(api, gh, waits):
    exhausted = {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1010"}
    api.on("GET /a", Reply(body={}, headers=exhausted))
    api.on("GET /b", Reply(body={}))
    gh.get("/a")
    gh.get("/b")
    assert waits == [11.0]


def test_token_from_environment(monkeypatch):
    monkeypatch.setenv("GH_TOKEN", "env-token")
    assert github.token() == "env-token"


def test_token_from_gh_cli(monkeypatch, fake_gh):
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    fake_gh('[ "$*" = "auth token" ] && echo cli-token\n')
    assert github.token() == "cli-token"


def test_no_token_is_an_error(monkeypatch, fake_gh):
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    fake_gh("echo 'not logged in' >&2; exit 1\n")
    with pytest.raises(AgtError, match="no GitHub token: set GH_TOKEN or run `gh auth login`"):
        github.token()


def test_etags_persist_across_clients(api, tmp_path):
    """The watcher's cache survives a restart: a new client's first GET is conditional."""
    cache = tmp_path / "state" / "etags.json"
    api.on(
        "GET /repos/o/r/issues",
        Reply(body=[{"number": 1}], headers={"ETag": '"v1"'}),
        Reply(304),
    )
    first = github.GitHub("t", api_url=api.url, etag_file=cache)
    first.get("/repos/o/r/issues")
    first.save_etags()
    second = github.GitHub("t", api_url=api.url, etag_file=cache)
    assert second.get("/repos/o/r/issues") == [{"number": 1}]
    assert api.requests[1]["headers"]["if-none-match"] == '"v1"'


def test_save_without_an_etag_file_is_an_error(gh):
    with pytest.raises(AssertionError):
        gh.save_etags()


@pytest.mark.parametrize("content", ["{not json", "[]", '{"u": 1}'])
def test_unreadable_etag_file_is_an_error(tmp_path, content):
    cache = tmp_path / "etags.json"
    cache.write_text(content)
    with pytest.raises(AgtError, match="etags.json"):
        github.GitHub("t", etag_file=cache)


def test_set_token_is_used_from_the_next_request(api, gh):
    api.on("GET /a", Reply(body={}), Reply(body={}))
    gh.get("/a")
    gh.set_token("fresh")
    gh.get("/a")
    assert [r["headers"]["authorization"] for r in api.requests] == [
        "Bearer secret-token",
        "Bearer fresh",
    ]


def test_graphql_posts_the_query_and_returns_its_data(api, gh):
    api.on("POST /graphql", Reply(body={"data": {"viewer": {"login": "x"}}}))
    assert gh.graphql("query { viewer { login } }", {"a": 1}) == {"viewer": {"login": "x"}}
    assert api.requests[0]["body"] == {"query": "query { viewer { login } }", "variables": {"a": 1}}


def test_graphql_errors_in_a_200_reply_are_raised(api, gh):
    errors = [{"message": "Resource not accessible"}, {"message": "and another"}]
    api.on("POST /graphql", Reply(body={"data": None, "errors": errors}))
    with pytest.raises(github.GitHubError, match="Resource not accessible; and another"):
        gh.graphql("mutation { x }", {})
