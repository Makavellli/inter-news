# 中文业务说明: 安全 HTTP 客户端, 含重试/限速/SSRF 防护。

"""Safe async HTTP client with retries, rate limiting and SSRF guard."""

from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import socket
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse

import httpx

DEFAULT_USER_AGENT = "inter-news/0.1 (private project)"
DEFAULT_MAX_RESPONSE_BYTES = 10_000_000
RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class FetchError(Exception):
    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class HttpResponse:
    url: str
    status_code: int
    headers: dict[str, str]
    text: str


def utcnow() -> datetime:
    return datetime.now(UTC)


def ensure_public_http_url(url: str) -> None:
    """Reject non-http(s) schemes and private/loopback/reserved addresses."""
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise FetchError(f"unsupported scheme: {parsed.scheme}")
    host = parsed.hostname
    if not host:
        raise FetchError("url has no host")
    if host.lower() == "localhost":
        raise FetchError("localhost is not allowed")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        addresses = socket.getaddrinfo(host, port)
    except socket.gaierror as exc:
        raise FetchError(f"cannot resolve host: {host}") from exc
    for info in addresses:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise FetchError(f"blocked non-public address: {ip}")


def _retry_after_seconds(headers: dict[str, str]) -> float | None:
    value = headers.get("retry-after")
    if not value:
        return None
    try:
        return float(value)
    except ValueError:
        try:
            parsed = parsedate_to_datetime(value)
            delta = parsed - datetime.now(UTC)
            return max(0.0, delta.total_seconds())
        except (TypeError, ValueError, OverflowError):
            return None


class RateLimiter:
    def __init__(self, min_interval_seconds: float = 1.0) -> None:
        self._min_interval = min_interval_seconds
        self._next_at = 0.0
        self._lock = asyncio.Lock()

    async def wait(self) -> None:
        async with self._lock:
            now = time.monotonic()
            if now < self._next_at:
                await asyncio.sleep(self._next_at - now)
            self._next_at = max(now, self._next_at) + self._min_interval


class HttpClient:
    """Injected HTTP dependency shared by all adapters."""

    def __init__(
        self,
        *,
        timeout_seconds: float = 20.0,
        max_retries: int = 2,
        backoff_seconds: float = 1.0,
        user_agent: str = DEFAULT_USER_AGENT,
        max_response_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
        transport: httpx.AsyncBaseTransport | None = None,
        min_request_interval: float = 1.0,
    ) -> None:
        self._timeout_seconds = timeout_seconds
        self._max_retries = max_retries
        self._backoff_seconds = backoff_seconds
        self._user_agent = user_agent
        self._max_response_bytes = max_response_bytes
        self._transport = transport
        self._limiter = RateLimiter(min_request_interval)

    async def get(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
    ) -> HttpResponse:
        ensure_public_http_url(url)
        request_headers = {"User-Agent": self._user_agent}
        if headers:
            request_headers.update(headers)

        last_error: FetchError | None = None
        for attempt in range(self._max_retries + 1):
            await self._limiter.wait()
            try:
                async with httpx.AsyncClient(
                    timeout=self._timeout_seconds,
                    follow_redirects=True,
                    transport=self._transport,
                    limits=httpx.Limits(max_connections=4, max_keepalive_connections=4),
                ) as client:
                    response = await client.get(url, headers=request_headers)
                    body = await response.aread()
                    if len(body) > self._max_response_bytes:
                        raise FetchError(
                            f"response too large: {len(body)} bytes",
                            status_code=response.status_code,
                        )
                    if response.status_code in RETRYABLE_STATUS and attempt < self._max_retries:
                        retry_after = _retry_after_seconds(dict(response.headers))
                        delay = (
                            retry_after
                            if retry_after is not None
                            else self._backoff_seconds * (2**attempt)
                        )
                        await asyncio.sleep(min(delay, 10.0))
                        continue
                    if response.status_code >= 400:
                        raise FetchError(
                            f"HTTP {response.status_code}",
                            status_code=response.status_code,
                        )
                    text = body.decode(response.encoding or "utf-8", errors="replace")
                    return HttpResponse(
                        url=str(response.url),
                        status_code=response.status_code,
                        headers=dict(response.headers),
                        text=text,
                    )
            except httpx.HTTPError as exc:
                last_error = FetchError(f"request failed: {exc}")
                if attempt < self._max_retries:
                    await asyncio.sleep(self._backoff_seconds * (2**attempt))
                    continue
                raise last_error from exc
        raise last_error if last_error else FetchError("unreachable")


def body_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()
