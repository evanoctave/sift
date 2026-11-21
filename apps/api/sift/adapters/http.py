"""Shared plumbing for real adapters: token-bucket rate limit, SQLite response cache, retry with jitter."""

import asyncio
import hashlib
import html
import json
import random
import re
import time
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Any

import httpx
import structlog

from sift.adapters.base import AdapterError, Blocked
from sift.db.models import HttpCache, utcnow
from sift.db.session import new_session

log = structlog.get_logger()
TRANSIENT = {408, 425, 429, 500, 502, 503, 504}


class RateLimiter:
    """Token bucket with a burst of one: at most `rate_per_s` requests per second, evenly spaced."""

    def __init__(self, rate_per_s: float) -> None:
        self.interval = 1.0 / rate_per_s if rate_per_s > 0 else 0.0
        self._next = 0.0
        self._lock = asyncio.Lock()

    async def wait(self) -> None:
        async with self._lock:
            now = time.monotonic()
            delay = self._next - now
            self._next = max(now, self._next) + self.interval
        if delay > 0:
            await asyncio.sleep(delay)


def cache_key(*parts: Any) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()


def cache_get(key: str) -> str | None:
    with new_session() as s:
        row = s.get(HttpCache, key)
        return row.body if row and row.expires_at > utcnow() else None


def cache_put(key: str, body: str, ttl_s: int) -> None:
    with new_session() as s:
        s.merge(HttpCache(key=key, body=body, expires_at=utcnow() + timedelta(seconds=ttl_s)))
        s.commit()


async def with_retry[T](fn: Callable[[], Awaitable[T]], attempts: int = 3, base_delay: float = 0.8) -> T:
    """Retries transient failures (network errors, 429, 5xx) with exponential backoff and jitter."""
    for attempt in range(1, attempts + 1):
        try:
            return await fn()
        except httpx.HTTPStatusError as e:
            if e.response.status_code not in TRANSIENT or attempt == attempts:
                raise
            reason = f"HTTP {e.response.status_code}"
        except httpx.TransportError as e:
            if attempt == attempts:
                raise
            reason = type(e).__name__
        delay = base_delay * 2 ** (attempt - 1) * random.uniform(0.6, 1.4)
        log.info("retrying", attempt=attempt, reason=reason, delay=round(delay, 2))
        await asyncio.sleep(delay)
    raise AssertionError("unreachable")


def explain(e: Exception, platform: str) -> AdapterError:
    """Turns transport-level failures into a typed error with a message fit for the UI."""
    if isinstance(e, AdapterError):
        return e
    if isinstance(e, httpx.HTTPStatusError):
        code = e.response.status_code
        if code in (401, 403):
            return Blocked(f"{platform} refused the request (HTTP {code})")
        if code == 429:
            return AdapterError(f"{platform} is rate limiting us (HTTP 429); try again in a few minutes")
        return AdapterError(f"{platform} returned HTTP {code}")
    if isinstance(e, httpx.TransportError):
        return AdapterError(f"could not reach {platform} ({type(e).__name__})")
    return AdapterError(f"{platform}: {e}")


def strip_html(markup: str) -> str:
    """Plain text from an HTML description. Scripts and styles are dropped entirely."""
    text = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", markup)
    text = re.sub(r"(?i)<br\s*/?>|</(p|div|li|tr|h\d)>", "\n", text)
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    return re.sub(r"\s*\n\s*", "\n", re.sub(r"[ \t\r\f\v]+", " ", text)).strip()
