from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Protocol

import httpx

from .errors import FetchError, RateLimitError

DEFAULT_ATTEMPTS = 4
DEFAULT_BASE_DELAY_SECONDS = 1.0
DEFAULT_MAX_DELAY_SECONDS = 30.0
HTTP_TOO_MANY_REQUESTS = 429

# 500, 502, 503, and 504 only matter as members of this set.
RETRY_STATUSES = frozenset({HTTP_TOO_MANY_REQUESTS, 500, 502, 503, 504})


@dataclass(frozen=True)
class Response:
    url: str
    status: int
    text: str
    headers: Mapping[str, str] = field(default_factory=dict)


class Fetcher(Protocol):
    async def get(self, url: str) -> Response: ...


class HttpFetcher:
    """GET with retries on network errors, 429, and 5xx.

    Any other status is returned to the caller, which knows what a 400 or 404
    means for its site.
    """

    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        attempts: int = DEFAULT_ATTEMPTS,
        base_delay: float = DEFAULT_BASE_DELAY_SECONDS,
        max_delay: float = DEFAULT_MAX_DELAY_SECONDS,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        log: logging.Logger | None = None,
    ) -> None:
        if attempts < 1:
            raise ValueError("attempts must be at least 1")
        self.client = client
        self.attempts = attempts
        self.base_delay = base_delay
        self.max_delay = max_delay
        self.sleep = sleep
        self.log = log or logging.getLogger(__name__)

    async def get(self, url: str) -> Response:
        error: FetchError | None = None
        for attempt in range(1, self.attempts + 1):
            retry_after: str | None = None
            try:
                r = await self.client.get(url)
            except httpx.TransportError as exc:
                error = FetchError(f"Network error ({exc.__class__.__name__})", url=url)
            else:
                if r.status_code not in RETRY_STATUSES:
                    return Response(url=url, status=r.status_code, text=r.text, headers=dict(r.headers))
                kind = RateLimitError if r.status_code == HTTP_TOO_MANY_REQUESTS else FetchError
                error = kind(f"HTTP {r.status_code} after {attempt} attempt(s)", url=url, status=r.status_code)
                retry_after = r.headers.get("retry-after")

            if attempt < self.attempts:
                delay = self._delay(attempt, retry_after)
                self.log.warning("Retrying url=%s attempt=%d error=%s wait=%.1fs", url, attempt, error, delay)
                await self.sleep(delay)

        assert error is not None
        raise error

    def _delay(self, attempt: int, retry_after: str | None) -> float:
        if retry_after:
            try:
                return min(self.max_delay, max(0.0, float(retry_after)))
            except ValueError:
                pass
        return min(self.max_delay, self.base_delay * 2 ** (attempt - 1))
