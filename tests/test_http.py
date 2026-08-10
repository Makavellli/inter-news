"""HTTP client safety, retry and size-limit tests."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx
import pytest

from club_news.sources.http import FetchError, HttpClient, ensure_public_http_url


def _run(coro: Any) -> Any:
    return asyncio.run(coro)


def test_get_returns_response() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="hello", headers={"content-type": "text/plain"})

    http = HttpClient(transport=httpx.MockTransport(handler))
    response = _run(http.get("https://example.com/page"))

    assert response.status_code == 200
    assert response.text == "hello"
    assert response.url == "https://example.com/page"


def test_retries_429_then_success() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(429, headers={"retry-after": "0"}, text="busy")
        return httpx.Response(200, text="ok")

    http = HttpClient(
        transport=httpx.MockTransport(handler),
        max_retries=2,
        backoff_seconds=0.01,
    )
    response = _run(http.get("https://example.com/page"))

    assert response.text == "ok"
    assert calls == 2


def test_404_is_not_retried() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(404, text="missing")

    http = HttpClient(
        transport=httpx.MockTransport(handler),
        max_retries=2,
        backoff_seconds=0.01,
    )
    with pytest.raises(FetchError) as exc_info:
        _run(http.get("https://example.com/missing"))

    assert exc_info.value.status_code == 404
    assert calls == 1


def test_response_size_limit() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="x" * 200)

    http = HttpClient(
        transport=httpx.MockTransport(handler),
        max_response_bytes=100,
    )
    with pytest.raises(FetchError, match="too large"):
        _run(http.get("https://example.com/big"))


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/x",
        "http://localhost/x",
        "http://10.0.0.1/x",
        "ftp://example.com/x",
    ],
)
def test_ensure_public_http_url_rejects_non_public(url: str) -> None:
    with pytest.raises(FetchError):
        ensure_public_http_url(url)
