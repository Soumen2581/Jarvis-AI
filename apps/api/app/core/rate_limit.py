"""Lightweight in-process sliding-window rate limiter for JARVIS endpoints (P1-6)."""

from __future__ import annotations

import time
from collections import defaultdict, deque

from fastapi import Depends, HTTPException, Request, status

from app.core.auth import AuthPrincipal, get_current_principal
from app.core.config import Settings, get_settings


class SlidingWindowRateLimiter:
    """Thread/task-safe single-process sliding window limiter (per minute)."""

    def __init__(self, *, window_seconds: float = 60.0) -> None:
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, *, limit: int) -> tuple[bool, int]:
        """Record a request if under limit. Returns (allowed, retry_after_seconds)."""
        if limit <= 0:
            return True, 0
        now = time.monotonic()
        cutoff = now - self.window_seconds
        bucket = self._hits[key]
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= limit:
            retry_after = max(1, int(bucket[0] + self.window_seconds - now) + 1)
            return False, retry_after
        bucket.append(now)
        return True, 0

    def reset(self) -> None:
        self._hits.clear()


_limiter = SlidingWindowRateLimiter()


def get_rate_limiter() -> SlidingWindowRateLimiter:
    return _limiter


def reset_rate_limiter() -> None:
    _limiter.reset()


async def enforce_jarvis_rate_limit(
    request: Request,
    principal: AuthPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_settings),
) -> None:
    """FastAPI dependency enforcing JARVIS_RATE_LIMIT_PER_MINUTE per principal/IP."""
    client_host = request.client.host if request.client else "unknown"
    actor = str(principal.user_id) if principal.user_id else f"{principal.username}:{client_host}"
    key = f"{request.url.path}:{actor}"
    allowed, retry_after = _limiter.check(key, limit=settings.jarvis_rate_limit_per_minute)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Please retry shortly.",
            headers={"Retry-After": str(retry_after)},
        )
