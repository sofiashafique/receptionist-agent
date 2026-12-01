"""Per-client sliding-window rate limiter.

Protects the public demo (and your LLM quota) from spam. In-memory, so it is per-instance;
fine for a single Cloud Run instance, swap for Redis if you scale out.
"""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable


class RateLimiter:
    def __init__(
        self, limit: int, window_seconds: float = 60.0, clock: Callable[[], float] = time.monotonic
    ):
        if limit < 1:
            raise ValueError("limit must be >= 1")
        self.limit = limit
        self.window = window_seconds
        self.clock = clock
        self._hits: dict[str, deque[float]] = {}

    def _prune(self, key: str, now: float) -> deque[float]:
        hits = self._hits.setdefault(key, deque())
        while hits and now - hits[0] >= self.window:
            hits.popleft()
        return hits

    def allow(self, key: str) -> bool:
        """Record a request for `key`; return False if it exceeds the limit."""
        now = self.clock()
        hits = self._prune(key, now)
        if len(hits) >= self.limit:
            return False
        hits.append(now)
        if len(self._hits) > 10_000:  # bound memory: drop idle clients
            self._hits = {k: v for k, v in self._hits.items() if v and now - v[-1] < self.window}
        return True

    def retry_after(self, key: str) -> int:
        """Seconds until `key` can make another request (0 if it can now)."""
        now = self.clock()
        hits = self._prune(key, now)
        if len(hits) < self.limit:
            return 0
        return max(1, int(self.window - (now - hits[0])) + 1)


def client_key(forwarded_for: str | None, peer: str | None) -> str:
    """Identify the caller. Behind a proxy (e.g. Cloud Run), each proxy appends the address it
    received the request from to X-Forwarded-For, so the right-most entry is the one added by
    our proxy; earlier entries are client-supplied and can be forged."""
    if forwarded_for:
        parts = [p.strip() for p in forwarded_for.split(",") if p.strip()]
        if parts:
            return parts[-1]
    return peer or "unknown"
